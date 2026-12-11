from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.api.routes.services import router as services_router
from app.core.settings import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    debug=settings.app_debug,
)

app.include_router(health_router)
app.include_router(services_router)
