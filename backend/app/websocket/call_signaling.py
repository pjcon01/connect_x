"""In-memory WebRTC call signalling for the authenticated chat WebSocket.

Media is never sent through this module. It only relays SDP and ICE metadata.
Call sessions intentionally live in memory; a Render restart ends active calls.
"""
import re
from datetime import datetime, timezone

CALL_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
CALL_EVENT_TYPES = {
    "call_invite",
    "call_accept",
    "call_reject",
    "call_busy",
    "call_end",
    "call_cancel",
    "call_offer",
    "call_answer",
    "call_ice_candidate",
}

# call_id -> {caller_id, callee_id, mode, status, created_at}
CALL_SESSIONS: dict[str, dict] = {}


def _peer_for(session: dict, user_id: int) -> int | None:
    if user_id == session["caller_id"]:
        return session["callee_id"]
    if user_id == session["callee_id"]:
        return session["caller_id"]
    return None


def _user_has_call(user_id: int) -> bool:
    return any(
        user_id in (session["caller_id"], session["callee_id"])
        for session in CALL_SESSIONS.values()
    )


async def _call_error(websocket, call_id: str | None, detail: str):
    await websocket.send_json({
        "type": "call_error",
        "call_id": call_id,
        "detail": detail,
    })


async def handle_call_event(
    user_id: int,
    data: dict,
    websocket,
    manager,
    get_user_name,
):
    """Validate a call event and relay it only to the other call participant."""
    event_type = data.get("type")
    call_id = data.get("call_id")

    if not isinstance(call_id, str) or not CALL_ID_PATTERN.fullmatch(call_id):
        await _call_error(websocket, None, "Invalid call identifier")
        return

    if event_type == "call_invite":
        try:
            recipient_id = int(data.get("to_user_id"))
        except (TypeError, ValueError):
            await _call_error(websocket, call_id, "Invalid call recipient")
            return

        mode = data.get("mode")
        if recipient_id <= 0 or recipient_id == user_id or mode not in {"audio", "video"}:
            await _call_error(websocket, call_id, "Invalid call request")
            return

        recipient_name = get_user_name(recipient_id)
        caller_name = get_user_name(user_id)
        if recipient_name is None or caller_name is None:
            await _call_error(websocket, call_id, "User not found")
            return

        if not manager.is_online(recipient_id):
            await websocket.send_json({"type": "call_unavailable", "call_id": call_id})
            return

        if _user_has_call(user_id) or _user_has_call(recipient_id):
            await websocket.send_json({"type": "call_busy", "call_id": call_id})
            return

        CALL_SESSIONS[call_id] = {
            "caller_id": user_id,
            "callee_id": recipient_id,
            "mode": mode,
            "status": "ringing",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        delivered = await manager.send_to_user(recipient_id, {
            "type": "incoming_call",
            "call_id": call_id,
            "from_user_id": user_id,
            "from_name": caller_name,
            "mode": mode,
        })
        if not delivered:
            CALL_SESSIONS.pop(call_id, None)
            await websocket.send_json({"type": "call_unavailable", "call_id": call_id})
            return

        await websocket.send_json({"type": "call_ringing", "call_id": call_id})
        return

    session = CALL_SESSIONS.get(call_id)
    if not session:
        await _call_error(websocket, call_id, "Call is no longer available")
        return

    peer_id = _peer_for(session, user_id)
    if peer_id is None:
        await _call_error(websocket, call_id, "You are not a participant in this call")
        return

    caller_id = session["caller_id"]
    callee_id = session["callee_id"]

    if event_type == "call_accept":
        if user_id != callee_id or session["status"] != "ringing":
            await _call_error(websocket, call_id, "This call cannot be accepted")
            return
        session["status"] = "accepted"
        await manager.send_to_user(caller_id, {
            "type": "call_accepted",
            "call_id": call_id,
            "from_user_id": user_id,
        })
        return

    if event_type in {"call_reject", "call_busy"}:
        if user_id != callee_id or session["status"] != "ringing":
            await _call_error(websocket, call_id, "Invalid call response")
            return
        CALL_SESSIONS.pop(call_id, None)
        await manager.send_to_user(caller_id, {
            "type": "call_rejected" if event_type == "call_reject" else "call_busy",
            "call_id": call_id,
            "from_user_id": user_id,
        })
        return

    if event_type in {"call_end", "call_cancel"}:
        CALL_SESSIONS.pop(call_id, None)
        await manager.send_to_user(peer_id, {
            "type": "call_ended",
            "call_id": call_id,
            "from_user_id": user_id,
        })
        return

    if event_type in {"call_offer", "call_answer"}:
        expected_sender = caller_id if event_type == "call_offer" else callee_id
        description = data.get("description")
        if user_id != expected_sender or session["status"] != "accepted":
            await _call_error(websocket, call_id, "Invalid call negotiation state")
            return
        if (
            not isinstance(description, dict)
            or description.get("type") != ("offer" if event_type == "call_offer" else "answer")
            or not isinstance(description.get("sdp"), str)
            or len(description["sdp"]) > 100_000
        ):
            await _call_error(websocket, call_id, "Invalid call description")
            return

        await manager.send_to_user(peer_id, {
            "type": event_type,
            "call_id": call_id,
            "from_user_id": user_id,
            "description": description,
        })
        return

    if event_type == "call_ice_candidate":
        candidate = data.get("candidate")
        if (
            not isinstance(candidate, dict)
            or not isinstance(candidate.get("candidate"), str)
            or len(candidate["candidate"]) > 5000
        ):
            await _call_error(websocket, call_id, "Invalid ICE candidate")
            return

        await manager.send_to_user(peer_id, {
            "type": "call_ice_candidate",
            "call_id": call_id,
            "from_user_id": user_id,
            "candidate": candidate,
        })
        return


async def end_calls_for_user(user_id: int, manager):
    """End active calls when a user's last WebSocket connection disconnects."""
    for call_id, session in list(CALL_SESSIONS.items()):
        if user_id not in (session["caller_id"], session["callee_id"]):
            continue
        peer_id = _peer_for(session, user_id)
        CALL_SESSIONS.pop(call_id, None)
        if peer_id is not None:
            await manager.send_to_user(peer_id, {
                "type": "call_ended",
                "call_id": call_id,
                "from_user_id": user_id,
                "reason": "connection_lost",
            })
