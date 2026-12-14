import getpass
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import User
from app.security import hash_password

DEMO_USERS = [
    ("executive@demo.example", "DEMO 임원", "executive"),
    ("staff@demo.example", "DEMO 직원", "staff"),
]


def main():
    if not os.environ["POSTGRES_DB"].endswith("_demo"):
        raise SystemExit("DEMO DB에서만 실행할 수 있습니다.")

    password = getpass.getpass("DEMO 계정 비밀번호 (12~128자): ")
    if not 12 <= len(password) <= 128:
        raise SystemExit("비밀번호 길이를 확인하세요.")

    with Session(engine) as db:
        for email, name, role in DEMO_USERS:
            if db.scalar(select(User.id).where(User.email == email)):
                print(f"이미 있음: {email}")
                continue
            db.add(
                User(
                    email=email,
                    name=name,
                    role=role,
                    password_hash=hash_password(password),
                )
            )
            print(f"생성: {email}")
        db.commit()


if __name__ == "__main__":
    main()