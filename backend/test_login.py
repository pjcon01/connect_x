import json
import getpass
import urllib.request
import urllib.error

BASE_URL = "http://127.0.0.1:8000"

for username in ["userone", "usertwo"]:
    password = getpass.getpass(f"Enter password for {username}: ")

    body = json.dumps({
        "username": username,
        "password": password
    }).encode()

    request = urllib.request.Request(
        f"{BASE_URL}/api/auth/login",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(request) as response:
            result = json.loads(response.read())
            print(f"{username}: LOGIN SUCCESS")
            print(f"Token received: {'Yes' if result.get('access_token') else 'No'}")
    except urllib.error.HTTPError as error:
        print(f"{username}: LOGIN FAILED - HTTP {error.code}")
    except Exception as error:
        print(f"{username}: ERROR - {type(error).__name__}")
