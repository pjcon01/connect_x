import getpass
from app.db.session import SessionLocal
from app.models.user import User
from app.services.auth_service import verify_password

db = SessionLocal()

try:
    for username in ["userone", "usertwo"]:
        user = db.query(User).filter(User.username == username).first()

        password = getpass.getpass(f"Enter password for {username}: ")

        result = verify_password(password, user.password_hash)

        print(f"{username}: PASSWORD {'MATCHES' if result else 'DOES NOT MATCH'}")

finally:
    db.close()
