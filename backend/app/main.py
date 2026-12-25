from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text

import os
from app.validator import router as validator_router
from app.operations import router as operations_router
from app.admin import account_manager
from fastapi import Depends
from app.assistant import router as assistant_router
from app.auth import router as auth_router
from app.briefing import router as briefing_router
from app.checks import router as checks_router
from app.customers import router as customers_router
from app.dashboard import router as dashboard_router
from app.db import engine
from app.documents import router as documents_router
from app.emails import router as emails_router
from app.files import router as files_router
from app.mail_ai import router as mail_ai_router
from app.notify import error_alert
from app.schedule import router as schedule_router
from app.work import router as work_router
from app.approvals import router as approvals_router
from app.admin import router as admin_router
from app.purchasing import router as purchasing_router
from app.orders import router as orders_router
from app.templates_api import router as templates_router
from app.generated import router as generated_router
from app.deliveries import router as deliveries_router
from app.suggest import router as suggest_router
from app.settlements import router as settlements_router
from app.business import router as business_router
from app.recurring import router as recurring_router

app = FastAPI(title="ITNB Executive AI")

for router in (
    auth_router,
    customers_router,
    work_router,
    schedule_router,
    dashboard_router,
    documents_router,
    files_router,
    checks_router,
    emails_router,
    orders_router,
    mail_ai_router,
    purchasing_router,
    templates_router,
    approvals_router,
    assistant_router,
    business_router,
    settlements_router,
    suggest_router,
    recurring_router,
    deliveries_router,
    generated_router,
    admin_router,
    briefing_router,
):
    if router in (auth_router, admin_router) or os.getenv("ENABLE_LEGACY") == "1":
        app.include_router(router)
    elif router is templates_router:
        app.include_router(router, dependencies=[Depends(account_manager)])

app.include_router(validator_router)
app.include_router(operations_router)


@app.middleware("http")
async def alert_errors(request: Request, call_next):
    try:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    except Exception as error:
        if os.getenv("ENABLE_LEGACY") == "1":
            await run_in_threadpool(error_alert, request.method, type(error).__name__)
        raise


@app.get("/api/health")
def health(response: Response):
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        response.status_code = 503
        return {"status": "error", "database": "disconnected"}
    return {"status": "ok", "database": "connected"}