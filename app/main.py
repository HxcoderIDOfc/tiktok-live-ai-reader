from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import settings
from app.tiktok_service import manager

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    manager.start_worker()
    if settings.default_tiktok_username:
        try:
            await manager.connect_tiktok(settings.default_tiktok_username)
        except Exception:
            pass
    yield
    await manager.disconnect_tiktok()


app = FastAPI(title="TikTok LIVE AI Reader", lifespan=lifespan)


class ConnectRequest(BaseModel):
    username: str


class SettingsUpdate(BaseModel):
    mode: Literal["ai_questions", "read_all_plus_ai", "tts_only"] | None = None
    tts_provider: Literal["fish_audio", "gtts", "edge"] | None = None
    voice: str | None = None
    cooldown_seconds: int | None = None
    read_username: bool | None = None


class TestCommentRequest(BaseModel):
    username: str = "PenontonTest"
    text: str


class TikFinityWebhookPayload(BaseModel):
    username: str | None = None
    nickname: str | None = None
    uniqueId: str | None = None
    comment: str | None = None
    text: str | None = None
    message: str | None = None


@app.get("/")
async def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/overlay")
async def overlay():
    return FileResponse(STATIC_DIR / "overlay.html")


@app.get("/health")
async def health():
    return {"ok": True, "connected": manager.is_connected, "username": manager.connected_username}


@app.post("/api/connect")
async def api_connect(body: ConnectRequest):
    try:
        await manager.connect_tiktok(body.username)
        return {"ok": True, "username": body.username.strip().lstrip("@")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/disconnect")
async def api_disconnect():
    await manager.disconnect_tiktok()
    return {"ok": True}


@app.post("/api/settings")
async def api_settings(body: SettingsUpdate):
    if body.mode is not None:
        manager.runtime.mode = body.mode
    if body.tts_provider is not None:
        manager.runtime.tts_provider = body.tts_provider
    if body.voice is not None:
        manager.runtime.voice = body.voice
    if body.cooldown_seconds is not None:
        manager.runtime.cooldown_seconds = max(0, min(120, body.cooldown_seconds))
    if body.read_username is not None:
        manager.runtime.read_username = body.read_username
    await manager.broadcast(manager.get_status_payload())
    return manager.get_status_payload()


@app.post("/api/test")
async def api_test(body: TestCommentRequest):
    accepted = await manager.enqueue_comment(
        body.username.strip() or "PenontonTest",
        body.text,
        source="test",
        bypass_cooldown=True,
    )
    return {"ok": accepted}


@app.post("/webhook/tikfinity")
async def tikfinity_webhook(
    payload: TikFinityWebhookPayload,
    x_webhook_secret: str | None = Header(default=None),
):
    if settings.webhook_secret and x_webhook_secret != settings.webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    user = payload.uniqueId or payload.username or payload.nickname or "Penonton"
    text = payload.comment or payload.text or payload.message or ""
    if not text.strip():
        return {"ok": False, "reason": "empty comment"}

    accepted = await manager.enqueue_comment(user, text, source="tikfinity")
    return {"ok": accepted}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await manager.register_ws(ws)
    try:
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        manager.unregister_ws(ws)
    except Exception:
        manager.unregister_ws(ws)
