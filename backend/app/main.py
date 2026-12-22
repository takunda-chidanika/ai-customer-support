"""Application entry point: builds the FastAPI app, registers the controllers, serves the dashboard."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.controller import (
    assistant_controller,
    attachment_controller,
    audit_controller,
    auth_controller,
    dashboard_controller,
    health_controller,
    knowledge_base_controller,
    sla_controller,
    stats_controller,
    twilio_controller,
    user_controller,
)
from app.service import audit

app = FastAPI(title="AI customer support")


@app.middleware("http")
async def remember_client_ip(request: Request, call_next):
    # The API is reachable only through nginx, which overwrites X-Real-IP with the real client.
    audit.client_ip.set(request.headers.get("x-real-ip") or (request.client.host if request.client else None))
    return await call_next(request)


app.include_router(health_controller.router)
app.include_router(auth_controller.router)
app.include_router(dashboard_controller.router)
app.include_router(knowledge_base_controller.router)
app.include_router(user_controller.router)
app.include_router(assistant_controller.router)
app.include_router(sla_controller.router)
app.include_router(audit_controller.router)
app.include_router(stats_controller.router)
app.include_router(twilio_controller.router)
app.include_router(attachment_controller.router)

# The built Angular dashboard (frontend/, `npm run build`). Mounted last, so the API wins.
DASHBOARD = Path(__file__).resolve().parents[2] / "frontend" / "dist" / "dashboard" / "browser"
if DASHBOARD.exists():

    class SpaFiles(StaticFiles):
        """Clean URLs (/tickets/4): a path that is not a file gets index.html, the app routes it."""

        async def get_response(self, path, scope):
            try:
                return await super().get_response(path, scope)
            except StarletteHTTPException as error:
                last = path.rsplit("/", 1)[-1]
                # Missing files (main-abc.js) stay 404; only app routes get the page.
                if error.status_code != 404 or path.startswith(("api/", "health")) or "." in last:
                    raise
                return await super().get_response("index.html", scope)

    app.mount("/", SpaFiles(directory=DASHBOARD, html=True), name="dashboard")
