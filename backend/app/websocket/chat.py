
from datetime import datetime, timezone
import re

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import (
    Column, DateTime, Index, Integer, JSON, MetaData, String, Table,
    delete as sql_delete, insert, select,
)
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.user import User

from .call_signaling import (
    CALL_EVENT_TYPES,
    end_calls_for_user,
    handle_call_event,
)

router = APIRouter()

MESSAGE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
MAX_MESSAGE_LENGTH = 4000

# Durable queue for messages that have not yet been acknowledged.
pending_metadata = MetaData()

pending_messages = Table(
    "pending_messages",
    pending_metadata,
    Column("message_id", String(128), primary_key=True),
    Column("sender_id", Integer, nullable=False, index=True),
    Column("recipient_id", Integer, nullable=False, index=True),
    Column("payload", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index(
        "ix_pending_messages_recipient_created",
        "recipient_id",
        "created_at",
    ),
)


def ensure_pending_messages_table():
    """Create the queue table if it does not exist."""
    db: Session = SessionLocal()
    try:
        pending_metadata.create_all(
            bind=db.get_bind(),
            tables=[pending_messages],
            checkfirst=True,
        )
    finally:
        db.close()


def store_pending_message(message: dict) -> bool:
    """Persist a message before attempting delivery."""
    db: Session = SessionLocal()
    try:
        existing = db.execute(
            select(
                pending_messages.c.sender_id,
                pending_messages.c.recipient_id,
            ).where(
                pending_messages.c.message_id == message["message_id"]
            )
        ).first()

        if existing:
            return (
                existing.sender_id == message["from_user_id"]
                and existing.recipient_id == message["to_user_id"]
            )

        db.execute(
            insert(pending_messages).values(
                message_id=message["message_id"],
                sender_id=message["from_user_id"],
                recipient_id=message["to_user_id"],
                payload=message,
                created_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        return True
    finally:
        db.close()


def get_pending_messages(recipient_id: int) -> list[dict]:
    db: Session = SessionLocal()
    try:
        rows = db.execute(
            select(pending_messages.c.payload)
            .where(pending_messages.c.recipient_id == recipient_id)
            .order_by(pending_messages.c.created_at.asc())
        ).scalars().all()

        return list(rows)
    finally:
        db.close()


def acknowledge_pending_message(message_id: str, recipient_id: int):
    """Delete only when the intended recipient acknowledges."""
    db: Session = SessionLocal()
    try:
        row = db.execute(
            select(pending_messages.c.sender_id).where(
                pending_messages.c.message_id == message_id,
                pending_messages.c.recipient_id == recipient_id,
            )
        ).first()

        if not row:
            return None

        db.execute(
            sql_delete(pending_messages).where(
                pending_messages.c.message_id == message_id,
                pending_messages.c.recipient_id == recipient_id,
            )
        )
        db.commit()

        return row.sender_id
    finally:
        db.close()


class ConnectionManager:
    def __init__(self):
        # One user can have multiple browser/device connections.
        self.active_connections: dict[int, set[WebSocket]] = {}

    async def connect(self, user_id: int, websocket: WebSocket):
        await websocket.accept()

        was_online = user_id in self.active_connections

        self.active_connections.setdefault(user_id, set()).add(websocket)

        return not was_online

    def disconnect(self, user_id: int, websocket: WebSocket):
        connections = self.active_connections.get(user_id)

        if not connections:
            return False

        connections.discard(websocket)

        if not connections:
            self.active_connections.pop(user_id, None)
            return True

        return False

    def is_online(self, user_id: int) -> bool:
        return bool(self.active_connections.get(user_id))

    def online_users(self) -> list[int]:
        return list(self.active_connections.keys())

    async def send_to_user(self, user_id: int, message: dict) -> bool:
        connections = self.active_connections.get(user_id, set()).copy()
        delivered = False

        for connection in connections:
            try:
                await connection.send_json(message)
                delivered = True
            except Exception:
                self.disconnect(user_id, connection)

        return delivered

    async def broadcast(
        self,
        message: dict,
        exclude_user: int | None = None,
    ):
        for user_id in list(self.active_connections.keys()):
            if user_id == exclude_user:
                continue

            await self.send_to_user(user_id, message)


manager = ConnectionManager()


def authenticate_token(token: str) -> int | None:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],
        )

        user_id = payload.get("sub")

        if user_id is None:
            return None

        return int(user_id)

    except (jwt.InvalidTokenError, ValueError, TypeError):
        return None


def valid_message_id(value) -> bool:
    return (
        isinstance(value, str)
        and MESSAGE_ID_PATTERN.fullmatch(value) is not None
    )


def valid_timestamp(value) -> bool:
    if not isinstance(value, str):
        return False

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.tzinfo is not None
    except ValueError:
        return False


def get_user_name(user_id: int) -> str | None:
    db: Session = SessionLocal()

    try:
        user = db.query(User).filter(User.id == user_id).first()
        return user.full_name if user else None
    finally:
        db.close()


async def send_error(websocket: WebSocket, detail: str):
    await websocket.send_json({
        "type": "error",
        "detail": detail,
    })


@router.websocket("/ws/chat")
async def chat_endpoint(websocket: WebSocket):

    # WebSocket authentication.
    token = websocket.query_params.get("token")

    if not token:
        await websocket.close(
            code=1008,
            reason="Authentication required",
        )
        return

    user_id = authenticate_token(token)

    if user_id is None:
        await websocket.close(
            code=1008,
            reason="Invalid authentication",
        )
        return

    sender_name = get_user_name(user_id)

    if sender_name is None:
        await websocket.close(
            code=1008,
            reason="User not found",
        )
        return

    try:
        ensure_pending_messages_table()
    except Exception:
        await websocket.close(
            code=1011,
            reason="Offline message storage unavailable",
        )
        return

    became_online = await manager.connect(user_id, websocket)

    try:
        # Send current online users to this connection.
        await websocket.send_json({
            "type": "presence_snapshot",
            "online_user_ids": [
                online_id
                for online_id in manager.online_users()
                if online_id != user_id
            ],
        })

        # Announce online only for the first connection.
        if became_online:
            await manager.broadcast(
                {
                    "type": "presence",
                    "user_id": user_id,
                    "status": "online",
                },
                exclude_user=user_id,
            )

        # Replay unacknowledged messages.
        for pending_message in get_pending_messages(user_id):
            await websocket.send_json(pending_message)

        while True:

            # Receive the event BEFORE reading its type.
            try:
                data = await websocket.receive_json()
            except ValueError:
                await send_error(websocket, "Invalid JSON message")
                continue

            if not isinstance(data, dict):
                await send_error(websocket, "Invalid message format")
                continue

            event_type = data.get("type")

            # ==========================================
            # WEBRTC VOICE / VIDEO CALL SIGNALLING
            # ==========================================
            if event_type in CALL_EVENT_TYPES:
                await handle_call_event(
                    user_id,
                    data,
                    websocket,
                    manager,
                    get_user_name,
                )
                continue

            # ==========================================
            # REAL-TIME TEXT MESSAGE
            # ==========================================
            if event_type == "message":

                try:
                    recipient_id = int(data.get("to_user_id"))
                except (ValueError, TypeError):
                    await send_error(websocket, "Invalid recipient ID")
                    continue

                message_id = data.get("message_id")
                message_text = data.get("text")
                sent_at = data.get("sent_at")
                reply_to_message_id = data.get("reply_to_message_id")
                reply_to_text = data.get("reply_to_text")

                if recipient_id <= 0 or recipient_id == user_id:
                    await send_error(websocket, "Invalid recipient")
                    continue

                if not valid_message_id(message_id):
                    await send_error(websocket, "Invalid message ID")
                    continue

                if not isinstance(message_text, str):
                    await send_error(websocket, "Message must be text")
                    continue

                message_text = message_text.strip()

                if not message_text or len(message_text) > MAX_MESSAGE_LENGTH:
                    await send_error(
                        websocket,
                        "Message must contain 1 to 4000 characters",
                    )
                    continue

                if not valid_timestamp(sent_at):
                    await send_error(
                        websocket,
                        "A valid timezone-aware sent_at timestamp is required",
                    )
                    continue

                if reply_to_message_id is not None:
                    if not valid_message_id(reply_to_message_id):
                        await send_error(
                            websocket,
                            "Invalid reply message ID",
                        )
                        continue

                    if (
                        not isinstance(reply_to_text, str)
                        or not reply_to_text.strip()
                        or len(reply_to_text) > MAX_MESSAGE_LENGTH
                    ):
                        await send_error(
                            websocket,
                            "Invalid reply preview",
                        )
                        continue
                else:
                    reply_to_text = None

                recipient_name = get_user_name(recipient_id)

                if recipient_name is None:
                    await send_error(websocket, "Recipient not found")
                    continue

                message = {
                    "type": "message",
                    "message_id": message_id,
                    "from_user_id": user_id,
                    "from_name": sender_name,
                    "to_user_id": recipient_id,
                    "text": message_text,
                    "sent_at": sent_at,
                    "reply_to_message_id": reply_to_message_id,
                    "reply_to_text": reply_to_text,
                    "received_at": datetime.now(timezone.utc).isoformat(),
                }

                try:
                    stored = store_pending_message(message)
                except Exception:
                    await send_error(
                        websocket,
                        "Unable to queue message for delivery",
                    )
                    continue

                if not stored:
                    await send_error(
                        websocket,
                        "Message ID already belongs to another delivery",
                    )
                    continue

                await websocket.send_json({
                    "type": "delivery_status",
                    "message_id": message_id,
                    "status": "queued",
                })

                # Durable queue remains until recipient acknowledgement.
                await manager.send_to_user(recipient_id, message)

            # ==========================================
            # MESSAGE ACKNOWLEDGEMENT
            # ==========================================
            elif event_type == "message_ack":

                message_id = data.get("message_id")

                if not valid_message_id(message_id):
                    await send_error(
                        websocket,
                        "Invalid message acknowledgement",
                    )
                    continue

                try:
                    sender_id = acknowledge_pending_message(
                        message_id,
                        user_id,
                    )
                except Exception:
                    await send_error(
                        websocket,
                        "Unable to acknowledge pending message",
                    )
                    continue

                if sender_id is not None:
                    await manager.send_to_user(
                        sender_id,
                        {
                            "type": "delivery_status",
                            "message_id": message_id,
                            "status": "delivered",
                        },
                    )

            # ==========================================
            # MESSAGE EDIT / DELETE / REACTION
            # ==========================================
            elif event_type in {
                "message_edit",
                "message_delete",
                "message_reaction",
            }:

                try:
                    recipient_id = int(data.get("to_user_id"))
                except (ValueError, TypeError):
                    await send_error(
                        websocket,
                        "Invalid event recipient",
                    )
                    continue

                message_id = data.get("message_id")

                if recipient_id <= 0 or recipient_id == user_id:
                    await send_error(
                        websocket,
                        "Invalid event recipient",
                    )
                    continue

                if not valid_message_id(message_id):
                    await send_error(websocket, "Invalid message ID")
                    continue

                if get_user_name(recipient_id) is None:
                    await send_error(websocket, "Recipient not found")
                    continue

                if event_type == "message_edit":

                    message_text = data.get("text")

                    if (
                        not isinstance(message_text, str)
                        or not message_text.strip()
                        or len(message_text.strip()) > MAX_MESSAGE_LENGTH
                    ):
                        await send_error(
                            websocket,
                            "Edited message must contain 1 to 4000 characters",
                        )
                        continue

                    forwarded = {
                        "type": "message_edit",
                        "message_id": message_id,
                        "from_user_id": user_id,
                        "to_user_id": recipient_id,
                        "text": message_text.strip(),
                        "edited_at": datetime.now(timezone.utc).isoformat(),
                    }

                elif event_type == "message_delete":

                    forwarded = {
                        "type": "message_delete",
                        "message_id": message_id,
                        "from_user_id": user_id,
                        "to_user_id": recipient_id,
                        "deleted_at": datetime.now(timezone.utc).isoformat(),
                    }

                else:

                    emoji = data.get("emoji")
                    action = data.get("action")

                    allowed_emojis = {
                        "❤️", "😂", "👍", "😮",
                        "😢", "🔥", "👏", "🙏",
                    }

                    if (
                        emoji not in allowed_emojis
                        or action not in {"add", "remove"}
                    ):
                        await send_error(websocket, "Invalid reaction")
                        continue

                    forwarded = {
                        "type": "message_reaction",
                        "message_id": message_id,
                        "from_user_id": user_id,
                        "to_user_id": recipient_id,
                        "emoji": emoji,
                        "action": action,
                    }

                await manager.send_to_user(recipient_id, forwarded)

            # ==========================================
            # READ RECEIPT
            # ==========================================
            elif event_type == "read_receipt":

                recipient_id = data.get("to_user_id")
                message_id = data.get("message_id")

                try:
                    recipient_id = int(recipient_id)
                except (ValueError, TypeError):
                    await send_error(
                        websocket,
                        "Invalid receipt recipient",
                    )
                    continue

                if recipient_id <= 0 or recipient_id == user_id:
                    await send_error(
                        websocket,
                        "Invalid receipt recipient",
                    )
                    continue

                if not valid_message_id(message_id):
                    await send_error(websocket, "Invalid message ID")
                    continue

                if get_user_name(recipient_id) is None:
                    await send_error(websocket, "Recipient not found")
                    continue

                receipt = {
                    "type": "read_receipt",
                    "message_id": message_id,
                    "from_user_id": user_id,
                    "to_user_id": recipient_id,
                    "read_at": datetime.now(timezone.utc).isoformat(),
                }

                delivered = await manager.send_to_user(
                    recipient_id,
                    receipt,
                )

                await websocket.send_json({
                    "type": "receipt_status",
                    "message_id": message_id,
                    "status": "delivered" if delivered else "offline",
                })

            # ==========================================
            # TYPING INDICATOR
            # ==========================================
            elif event_type == "typing":

                try:
                    recipient_id = int(data.get("to_user_id"))
                except (ValueError, TypeError):
                    await send_error(websocket, "Invalid recipient")
                    continue

                if recipient_id <= 0 or recipient_id == user_id:
                    await send_error(websocket, "Invalid recipient")
                    continue

                if get_user_name(recipient_id) is None:
                    await send_error(websocket, "Recipient not found")
                    continue

                await manager.send_to_user(
                    recipient_id,
                    {
                        "type": "typing",
                        "from_user_id": user_id,
                        "is_typing": bool(data.get("is_typing", False)),
                    },
                )

            else:
                await send_error(websocket, "Unsupported event type")

    except WebSocketDisconnect:
        pass

    finally:
        became_offline = manager.disconnect(user_id, websocket)

        # Only end calls and announce offline when the last connection closes.
        if became_offline:

            await end_calls_for_user(user_id, manager)

            await manager.broadcast(
                {
                    "type": "presence",
                    "user_id": user_id,
                    "status": "offline",
                },
                exclude_user=user_id,
            )
