import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import User
from app.security import hash_password


def main():
    email = input("이메일: ").strip().lower()
    name = input("이름: ").strip()
    role = input("권한 (admin/executive/staff): ").strip()
    password = getpass.getpass("비밀번호 (12~128자): ")

    if "@" not in email or not name or role not in ("admin", "executive", "staff"):
        raise SystemExit("이메일, 이름, 권한을 확인하세요.")
    if not 12 <= len(password) <= 128:
        raise SystemExit("비밀번호 길이를 확인하세요.")
    if password != getpass.getpass("비밀번호 확인: "):
        raise SystemExit("비밀번호가 다릅니다.")

    with Session(engine) as db:
        if db.scalar(select(User.id).where(User.email == email)):
            raise SystemExit("이미 있는 이메일입니다.")
        db.add(
            User(
                email=email,
                name=name,
                role=role,
                password_hash=hash_password(password),
            )
        )
        db.commit()
    print("계정을 만들었습니다.")


if __name__ == "__main__":
    main()