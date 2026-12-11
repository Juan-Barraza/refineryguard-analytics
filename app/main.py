from fastapi import FastAPI

from app.api.analysis import router as analysis_router
from app.api.assistant import router as assistant_router
from app.api.health import router as health_router

app = FastAPI(title="Demand Analysis API", version="0.1.0")
app.include_router(health_router)
app.include_router(analysis_router)
app.include_router(assistant_router)
