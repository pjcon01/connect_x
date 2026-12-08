import asyncio
import getpass
import json
import urllib.request
import websockets

BASE_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8000/ws/chat"


def login(username, password):
    body = json.dumps({
        "username": username,
        "password": password
    }).encode("utf-8")

    request = urllib.request.Request(
        f"{BASE_URL}/api/auth/login",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request) as response:
        return json.loads(response.read())


async def receive_event(websocket, expected_type, timeout=10):
    while True:
        raw = await asyncio.wait_for(
            websocket.recv(),
            timeout=timeout
        )

        event = json.loads(raw)

        if event.get("type") == expected_type:
            return event

        print("IGNORED EVENT:", event.get("type"))


async def test_chat():
    print("\nCONNECTX TWO-USER CHAT TEST\n")

    password1 = getpass.getpass("Password for userone: ")
    password2 = getpass.getpass("Password for usertwo: ")

    try:
        account1 = login("userone", password1)
        account2 = login("usertwo", password2)

    except Exception as error:
        print("\nLOGIN FAILED:", type(error).__name__, error)
        return

    token1 = account1["access_token"]
    token2 = account2["access_token"]

    print("\nBoth accounts logged in successfully.")

    try:
        async with (
            websockets.connect(f"{WS_URL}?token={token1}") as user1,
            websockets.connect(f"{WS_URL}?token={token2}") as user2
        ):
            print("Both WebSocket connections established.")

            message = {
                "type": "message",
                "message_id": "connectx-test-001",
                "to_user_id": 2,
                "text": "Hello from userone! ConnectX real-time chat test.",
                "sent_at": "2026-12-08T20:00:00+05:30"
            }

            print("\nSending message from userone to usertwo...")

            await user1.send(json.dumps(message))

            received = await receive_event(user2, "message")
            acknowledgement = await receive_event(
                user1,
                "delivery_status"
            )

            print("\nMESSAGE RECEIVED BY USERTWO:")
            print(json.dumps(received, indent=2))

            print("\nDELIVERY ACKNOWLEDGEMENT:")
            print(json.dumps(acknowledgement, indent=2))

            if (
                received.get("text") == message["text"]
                and received.get("from_user_id") == 1
                and received.get("to_user_id") == 2
                and acknowledgement.get("message_id") == message["message_id"]
                and acknowledgement.get("status") == "delivered"
            ):
                print("\nSUCCESS: REAL-TIME CHAT IS WORKING!")
            else:
                print("\nTEST FAILED: Unexpected message or acknowledgement.")

    except Exception as error:
        print(
            "\nWEBSOCKET TEST FAILED:",
            type(error).__name__,
            error
        )


if __name__ == "__main__":
    asyncio.run(test_chat())
