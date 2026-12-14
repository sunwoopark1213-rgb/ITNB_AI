from fastapi import FastAPI, Response
from sqlalchemy import text
from app.auth import router as auth_router
from app.customers import router as customers_router
from app.work import router as work_router
from app.schedule import router as schedule_router
from app.dashboard import router as dashboard_router
from app.documents import router as documents_router
from app.files import router as files_router
from app.checks import router as checks_router
from app.emails import router as emails_router
from app.mail_ai import router as mail_ai_router
from app.assistant import router as assistant_router

from app.db import engine

app = FastAPI(title="ITNB Executive AI")
app.include_router(auth_router)
app.include_router(customers_router)
app.include_router(work_router)
app.include_router(schedule_router)
app.include_router(dashboard_router)
app.include_router(documents_router)
app.include_router(files_router)
app.include_router(checks_router)
app.include_router(emails_router)
app.include_router(mail_ai_router)
app.include_router(assistant_router)

@app.get("/api/health")
def health(response: Response):
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        response.status_code = 503
        return {"status": "error", "database": "disconnected"}
    return {"status": "ok", "database": "connected"}