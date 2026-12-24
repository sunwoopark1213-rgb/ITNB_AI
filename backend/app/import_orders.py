"""Local CLI for the two approved purchase-order formats. Never store samples in Git."""

from getpass import getpass
from pathlib import Path
import sys
import os
import unicodedata

from fastapi.testclient import TestClient
from app.main import app
from app.template_analysis import detect_kind, MAX_SIZE

FORMATS = {
    "ITNB": (
        ".xlsx",
        "발주서!C4 발주일(TODAY 확인), C21:C22 내역, G 수량, H 단가, K21:L22 병합 합계",
    ),
    os.environ.get("ORDER_OWNER", "외부양식"): (
        ".docx",
        "1표 발주번호·발주일·납기, 3표 VAT 포함 총액, 4표 2~10행 품목·규격·수량·단가·공급가액·부가세",
    ),
}


def collect(folder):
    selected = {}
    for path in folder.rglob("*"):
        name = unicodedata.normalize("NFC", path.name)
        if path.is_symlink() or not path.is_file() or "발주서" not in name:
            continue
        for owner, (ext, note) in FORMATS.items():
            if (
                not name.startswith((owner + "_", owner + " "))
                or path.suffix.lower() != ext
            ):
                continue
            if owner in selected or path.stat().st_size > MAX_SIZE:
                raise ValueError(f"{owner} 발주서 중복 또는 용량 초과")
            data = path.read_bytes()
            detect_kind(name, data)
            selected[owner] = (name, data, note)
    if selected.keys() != FORMATS.keys():
        raise ValueError("두 회사의 발주서 양식을 각각 하나씩 준비하세요.")
    return selected


def register(client, selected):
    def api(method, url, **kwargs):
        response = client.request(method, "/api/" + url, **kwargs)
        response.raise_for_status()
        return response.json()

    groups = {g["name"]: g["id"] for g in api("GET", "template-groups")}
    for owner, (name, data, note) in selected.items():
        gid = (
            groups.get(owner)
            or api("POST", "template-groups", json={"name": owner})["id"]
        )
        fields = dict(group_id=gid, doc_type="발주서")
        if api("GET", "templates", params=fields):
            print(owner, "기존 발주서 유지. 변경은 버전 관리에서 진행하세요.")
            continue
        result = api(
            "POST",
            "templates",
            data=dict(fields, name=owner + " 발주서", description=note),
            files={"file": (name, data)},
        )
        print(owner, result["current_version"]["version_no"], "등록 완료")


if __name__ == "__main__":
    selected = collect(Path(sys.argv[1]))
    for owner, item in selected.items():
        print(owner, item[0])
    if input("로그인 사용자가 볼 수 있는 양식으로 등록할까요? (yes) ") != "yes":
        sys.exit(0)
    with TestClient(app, base_url="https://testserver") as client:
        response = client.post(
            "/api/auth/login",
            json={"email": input("관리자 이메일: "), "password": getpass("비밀번호: ")},
        )
        response.raise_for_status()
        try:
            if response.json()["role"] != "admin":
                raise SystemExit("관리자만 등록 가능합니다.")
            register(client, selected)
        finally:
            client.post("/api/auth/logout")
