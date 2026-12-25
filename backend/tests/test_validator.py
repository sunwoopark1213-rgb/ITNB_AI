import io
import os

if not os.getenv("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("test only")
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import files
from app.db import engine
from app.inspect_docs import extract, inspect
from app.main import app
from app.models import (
    AuditLog,
    Customer,
    Project,
    User,
    UserSession,
    ValidationRun,
    ValidationSettings,
)
from app.security import hash_password
from app.validator import Rule

url = "/api/validator"
sample = "품명,모델,수량,단가,공급가액,부가세\n서버,X,2,100,200,20\n합계,,,,200,20\n총금액,220\n"


def test_formats():
    book = Workbook()
    s = book.active
    for line in sample.splitlines():
        s.append(line.split(","))
    b = io.BytesIO()
    book.save(b)
    x = extract("test.xlsx", b.getvalue())
    assert x["items"][0]["단가"]["at"] == "Sheet!D2"
    doc = Document()
    t = doc.add_table(rows=2, cols=3)
    for c, v in zip(t._cells, ["품명", "수량", "단가", "서버", "2", "100"]):
        c.text = v
    b = io.BytesIO()
    doc.save(b)
    assert extract("test.docx", b.getvalue())["items"][0]["수량"]["value"] == "2"


def test_math():
    def read(s):
        return extract("x.csv", s.encode())

    policy = Rule(kind="발주서", required=["수량", "품명", "단가", "합계"]).model_dump()
    normal = read(sample)
    assert all(x["status"] == "정상" for x in inspect(normal, [], policy, {}))
    errors = inspect(
        read(sample.replace("2,100,200,20", "1,100,200,25")), [normal], policy, {}
    )
    assert {"오류", "주의"} <= {x["status"] for x in errors}
    assert any(x["key"] == "행 부가세" and x["status"] == "오류" for x in errors)
    assert any(x["key"] == "수량 × 단가" and x["status"] == "오류" for x in errors)
    assert any(
        x["status"] == "확인 불가" for x in inspect(read("blank"), [], policy, {})
    )


@pytest.fixture
def users(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    monkeypatch.delenv("NAS_MARKER", raising=False)

    def clear():
        with Session(engine) as db:
            for m in (
                ValidationRun,
                ValidationSettings,
                Project,
                Customer,
                AuditLog,
                UserSession,
                User,
            ):
                db.execute(delete(m))
            db.commit()

    clear()
    clients = []
    try:
        for name in ("admin", "reviewer", "worker"):
            email = name + "@test.invalid"
            pw = "test-only-123456"
            with Session(engine) as db:
                db.add(
                    User(
                        email=email,
                        name=name,
                        role="admin" if name == "admin" else "staff",
                        password_hash=hash_password(pw),
                    )
                )
                db.commit()
            c = TestClient(app)
            c.post(
                "/api/auth/login", json={"email": email, "password": pw}
            ).raise_for_status()
            clients.append(c)
        yield clients
    finally:
        clear()


def test_flow(users, monkeypatch):
    admin, reviewer, worker = users

    def uid(c):
        return str(c.get("/api/auth/me").json()["id"])

    config = dict(
        name="P",
        customer="C",
        members={
            uid(reviewer): dict(role="검토자", price="매입"),
            uid(worker): dict(price="일반"),
        },
    )
    pid = admin.put(url + "/projects/0", json=config).json()["id"]

    def submit(**kw):
        return admin.post(
            url + "/runs",
            data=dict(pid=pid, scope="매입", kind="발주서", **kw),
            files={"uploads": ("x.csv", sample.encode())},
        )

    r = submit()
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    path = url + "/runs/" + str(rid)
    assert worker.get(path).status_code == 403 and not worker.get(url + "/runs").json()
    assert reviewer.get(path + "/file/0").status_code == 403
    assert admin.get(path + "/file/0").content == sample.encode()
    assert admin.get(path + "/file/-1").content.startswith(b"PK")
    assert admin.post(path + "/review", data={"note": "self"}).status_code == 403
    assert reviewer.post(path + "/review", data={"note": "OK"}).status_code == 200
    assert submit(previous=rid).status_code == 200
    assert submit(previous=rid).status_code == 409
    monkeypatch.setenv("NAS_MARKER", "unmounted")
    assert (
        submit().status_code == 503 and admin.get(path + "/file/0").status_code == 503
    )
    assert len(admin.get(url + "/runs").json()) == 2
    if os.getenv("ENABLE_LEGACY") != "1":
        assert worker.get("/api/templates").status_code == 403
        assert admin.get("/api/emails").status_code == 404


def test_merged_order_and_dynamic_date():
    book = Workbook()
    sheet = book.active
    sheet.title = "발주서"
    sheet.merge_cells("I18:J18")
    sheet.merge_cells("K21:L22")
    for k, v in {
        "C4": "=TODAY()",
        "I18": "합 계",
        "K18": 330,
        "C20": "상 세 내 역\nDESCRIPTION",
        "G20": "수량",
        "H20": "단가",
        "K20": "합계",
        "C21": "a",
        "C22": "b",
        "G21": 2,
        "H21": 100,
        "G22": 1,
        "H22": 100,
        "K21": 300,
    }.items():
        sheet[k] = v
    out = io.BytesIO()
    book.save(out)
    d = extract("demo.xlsx", out.getvalue())
    assert d["fields"]["합계"]["at"] == "발주서!K18"
    assert len(d["items"]) == 2
    policy = Rule(kind="발주서", required=["품명", "수량", "단가", "합계"]).model_dump()
    results = inspect(d, [], policy, {})
    assert {x["status"] for x in results} == {"주의", "정상"}


def test_project_scope_and_rules(users):
    admin, reviewer, worker = users
    pid = admin.put(
        url + "/projects/0", json={"customer": "회사", "name": "프로젝트"}
    ).json()["id"]
    rule = {"kind": "납품확인서", "required": ["품명", "수량", "시리얼"]}
    assert worker.post(url + "/rules/" + str(pid), json=rule).status_code == 403
    assert admin.post(url + "/rules/" + str(pid), json=rule).json()["version"] == 1

    def send(ref):
        return admin.post(
            url + "/runs",
            data=dict(pid=pid, kind="납품확인서", scope="일반"),
            files=[
                (
                    "uploads",
                    ("delivery.csv", "품명,수량,시리얼\na,1,S1\nb,1,S1".encode()),
                ),
                ("uploads", ("reference.csv", ref.encode())),
            ],
        )

    assert send("고객사,타사\n품명,수량\na,1").status_code == 409
    r = send("고객사,회사\n품명,수량\na,1")
    assert r.status_code == 200
    assert "시리얼 중복" in r.json()["errors"]
    path = url + "/runs/" + str(r.json()["id"])
    assert reviewer.get(path).status_code == 403
    assert reviewer.get(path + "/file/0").status_code == 403
    assert not reviewer.get(url + "/workspace").json()["projects"]
    assert admin.get(path).json()["policy"]["version"] == 1


def test_ledger(users):
    admin, reviewer, worker = users
    uid = worker.get("/api/auth/me").json()["id"]
    cfg = dict(customer="C", name="P", members={str(uid): dict(price="매입")})
    pid = admin.put(url + "/projects/0", json=cfg).json()["id"]
    endpoint = url + f"/operations/{pid}"
    data = dict(
        category="매입", model="PN-1", qty=2, price=100, partner="S", start="2026-01-01"
    )
    assert worker.post(endpoint, json=data).status_code == 403
    assert reviewer.get(url + "/operations").status_code == 403
    assert admin.post(endpoint, json={**data, "model": " "}).status_code == 422
    assert admin.post(endpoint, json={**data, "qty": -1}).status_code == 422
    item = admin.post(endpoint, json=data).json()
    assert admin.post(endpoint, json=data).status_code == 409
    change = endpoint + "?replace=" + item["id"]
    assert admin.post(change, json={**data, "price": 120}).is_success
    assert admin.post(change, json=data).status_code == 409
    assert admin.post(
        endpoint, json={**data, "category": "판매", "price": 150}
    ).is_success
    assert admin.put(url + f"/projects/{pid}", json={**cfg, "version": 1}).is_success
    assert "ledger" not in worker.get(url + "/workspace").text
    report = admin.get(url + "/operations").json()["projects"][0]
    from openpyxl import load_workbook

    assert worker.get(url + "/ledger.xlsx").status_code == 403
    book = load_workbook(io.BytesIO(admin.get(url + "/ledger.xlsx").content))
    assert book["월별 실적"]["G2"].value == 60
    assert book["분기별 실적"]["H2"].value == 0.2
    assert report["totals"]["이익률"] == 20
    assert report["totals"]["이익"] == 60
    asset = dict(**{**data, "category": "장비", "qty": 1, "price": 0, "ref": "ABC"})
    assert admin.post(endpoint, json=asset).is_success
    assert admin.post(endpoint, json=asset).status_code == 409
    assert admin.post(endpoint, json={**asset, "end": "2025-12-01"}).status_code == 422
    assert admin.post(endpoint, json={**asset, "category": "호환"}).status_code == 422


def test_preview_and_duplicate(users):
    import json

    a, _, _ = users
    pid = a.put(
        url + "/projects/0", json=dict(customer="C", name="P", order="ORD1")
    ).json()["id"]
    data = dict(pid=pid, scope="매입", kind="발주서")
    f = ("order.csv", sample.encode())
    d = a.post(url + "/preview", data=data, files={"upload": f}).json()
    assert d["items"][0]["수량"]["value"] == "2"
    assert not a.get(url + "/runs").json()

    def post(changes):
        return a.post(
            url + "/runs",
            data={**data, "corrections": json.dumps(changes)},
            files={"uploads": f},
        )

    assert post({"fake": "x"}).status_code == 422
    assert post({}).is_success
    result = post({}).json()
    checks = a.get(url + "/runs/" + str(result["id"])).json()["checks"]
    assert {"발주번호 중복", "동일 품목·수량·단가"} <= {x["key"] for x in checks}
    corrected = post({d["items"][0]["수량"]["at"]: "3"}).json()
    details = a.get(url + "/runs/" + str(corrected["id"])).json()
    assert details["docs"][0]["items"][0]["수량"]["original"] == "2"
    assert corrected["counts"]["오류"] > 0


def test_private_templates(users):
    import shutil
    from pathlib import Path

    a, _, _ = users
    pid = a.put(
        url + "/projects/0",
        json=dict(customer="C", name="P", order="ORD1", supplier="S"),
    ).json()["id"]
    data = dict(issued="2026-01-02", lines=[dict(name="server", qty=2, price=100)])
    endpoint = url + f"/forms/{pid}/"
    assert a.post(endpoint + "order", json=data).status_code == 503
    folder = files.FILES_DIR / "Templates"
    folder.mkdir()
    (folder / "ITNB_order.xlsx").write_bytes(b"invalid")
    assert a.post(endpoint + "order", json=data).status_code == 409
    if os.getenv("ITNB_TEST_FORMS"):
        for kind, filename in [
            ("order", "ITNB_order.xlsx"),
            ("acceptance", "DB_acceptance.docx"),
        ]:
            shutil.copyfile(
                Path(os.environ["ITNB_TEST_FORMS"]) / filename, folder / filename
            )
            res = a.post(endpoint + kind, json=data)
            res.raise_for_status()
            doc = extract(filename, res.content)
            assert doc["items"][0]["수량"]["value"] == "2"
            if kind == "order":
                assert doc["fields"]["합계"]["value"] == "220"
                assert doc["fields"]["발주번호"]["value"] == "ORD1"
            else:
                assert doc["fields"]["프로젝트"]["value"] == "P"
