from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.worker import start_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_worker(tick_minutes=1)
    yield
    # shutdown


app = FastAPI(
    title="Trend Watching API",
    description="Monitors short videos from TikTok, Reels, Shorts, VK Clips",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api", tags=["api"])


@app.get("/")
def root():
    return {"status": "ok", "service": "trend-watching-api"}
