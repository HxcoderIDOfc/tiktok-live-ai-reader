import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket
from TikTokLive import TikTokLiveClient
from TikTokLive.client.web.web_settings import WebDefaults
from TikTokLive.events import CommentEvent, ConnectEvent, DisconnectEvent

from app.ai_client import ask_ai
from app.config import settings
from app.tts import synthesize_speech_base64

logger = logging.getLogger("tiktok_ai")

QUESTION_PREFIXES = ("!tanya", "/tanya", "!ai", "/ai")
QUESTION_WORDS = (
    "apa", "apakah", "kenapa", "mengapa", "gimana", "bagaimana",
    "siapa", "kapan", "dimana", "di mana", "berapa", "bisakah",
    "bolehkah", "kenapakah", "tolong jelaskan", "jelasin",
)


def is_question(text: str) -> tuple[bool, str]:
    """Return (is_question, cleaned_text)."""
    cleaned = text.strip()
    lower = cleaned.lower()

    for prefix in QUESTION_PREFIXES:
        if lower.startswith(prefix):
            stripped = cleaned[len(prefix):].strip(" :,-")
            return bool(stripped), stripped or cleaned

    if "?" in cleaned:
        return True, cleaned

    for word in QUESTION_WORDS:
        if re.match(rf"^{re.escape(word)}\b", lower):
            return True, cleaned

    return False, cleaned


@dataclass
class RuntimeConfig:
    mode: str = "ai_questions"  # "ai_questions" | "read_all_plus_ai" | "tts_only"
    tts_provider: str = field(default_factory=lambda: settings.default_tts_provider)
    voice: str = field(default_factory=lambda: settings.default_voice)
    cooldown_seconds: int = 10
    max_comment_length: int = 250
    read_username: bool = True


class StreamManager:
    def __init__(self) -> None:
        self.runtime = RuntimeConfig()
        self.clients: set[WebSocket] = set()
        self.queue: asyncio.Queue[dict[str, str]] = asyncio.Queue(maxsize=30)
        self.user_last_seen: dict[str, float] = {}
        self.tiktok_client: TikTokLiveClient | None = None
        self.tiktok_task: asyncio.Task[Any] | None = None
        self.worker_task: asyncio.Task[Any] | None = None
        self.connected_username: str | None = None
        self.is_connected: bool = False

    def start_worker(self) -> None:
        if self.worker_task is None or self.worker_task.done():
            self.worker_task = asyncio.create_task(self._process_queue())

    async def register_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        await ws.send_json(self.get_status_payload())

    def unregister_ws(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def get_status_payload(self) -> dict[str, Any]:
        return {
            "type": "status",
            "connected": self.is_connected,
            "username": self.connected_username,
            "settings": {
                "mode": self.runtime.mode,
                "tts_provider": self.runtime.tts_provider,
                "voice": self.runtime.voice,
                "cooldown_seconds": self.runtime.cooldown_seconds,
                "read_username": self.runtime.read_username,
            },
        }

    async def connect_tiktok(self, username: str) -> None:
        clean_user = username.strip().lstrip("@")
        if not clean_user:
            raise ValueError("Username TikTok tidak boleh kosong.")

        await self.disconnect_tiktok()

        if settings.euler_api_key:
            WebDefaults.tiktok_sign_api_key = settings.euler_api_key

        client = TikTokLiveClient(unique_id=f"@{clean_user}")

        @client.on(ConnectEvent)
        async def on_connect(event: ConnectEvent) -> None:
            self.is_connected = True
            self.connected_username = clean_user
            await self.broadcast(self.get_status_payload())

        @client.on(DisconnectEvent)
        async def on_disconnect(event: DisconnectEvent) -> None:
            self.is_connected = False
            await self.broadcast(self.get_status_payload())

        @client.on(CommentEvent)
        async def on_comment(event: CommentEvent) -> None:
            user = getattr(event.user, "unique_id", None) or getattr(event.user, "nickname", "Penonton")
            comment = (event.comment or "").strip()
            if comment:
                await self.enqueue_comment(user, comment, source="tiktok")

        self.tiktok_client = client
        self.connected_username = clean_user
        self.tiktok_task = asyncio.create_task(self._run_tiktok_client(client, clean_user))

    async def _run_tiktok_client(self, client: TikTokLiveClient, username: str) -> None:
        try:
            await client.start()
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.exception("TikTok connection error")
            self.is_connected = False
            await self.broadcast(self.get_status_payload())
            await self.broadcast({
                "type": "error",
                "message": f"Gagal terhubung ke @{username}: {exc}",
            })

    async def disconnect_tiktok(self) -> None:
        if self.tiktok_client is not None:
            try:
                await self.tiktok_client.disconnect()
            except Exception:
                pass
            self.tiktok_client = None
        if self.tiktok_task is not None and not self.tiktok_task.done():
            self.tiktok_task.cancel()
            self.tiktok_task = None
        self.is_connected = False
        self.connected_username = None
        await self.broadcast(self.get_status_payload())

    async def enqueue_comment(self, username: str, text: str, source: str = "tiktok", bypass_cooldown: bool = False) -> bool:
        text = text.strip()
        if not text or len(text) > self.runtime.max_comment_length:
            return False

        now = time.monotonic()
        if not bypass_cooldown and self.runtime.cooldown_seconds > 0:
            last = self.user_last_seen.get(username, 0.0)
            if now - last < self.runtime.cooldown_seconds:
                return False
            self.user_last_seen[username] = now

        await self.broadcast({
            "type": "comment",
            "username": username,
            "text": text,
            "source": source,
        })

        if self.queue.full():
            return False

        await self.queue.put({"username": username, "text": text})
        return True

    async def _process_queue(self) -> None:
        while True:
            item = await self.queue.get()
            try:
                username = item["username"]
                raw_text = item["text"]
                mode = self.runtime.mode
                question_flag, cleaned_q = is_question(raw_text)

                if mode == "ai_questions" and not question_flag:
                    continue

                if mode in ("ai_questions", "read_all_plus_ai") and question_flag:
                    answer = await ask_ai(username, cleaned_q)
                    spoken_text = (
                        f"Pertanyaan dari {username}: {cleaned_q}. {answer}"
                        if self.runtime.read_username
                        else answer
                    )
                    audio_uri = await synthesize_speech_base64(
                        spoken_text, self.runtime.voice, self.runtime.tts_provider
                    )
                    await self.broadcast({
                        "type": "speech",
                        "kind": "ai_answer",
                        "username": username,
                        "question": cleaned_q,
                        "answer": answer,
                        "audio": audio_uri,
                    })
                elif mode in ("read_all_plus_ai", "tts_only"):
                    spoken_text = f"{username} bilang: {raw_text}" if self.runtime.read_username else raw_text
                    audio_uri = await synthesize_speech_base64(
                        spoken_text, self.runtime.voice, self.runtime.tts_provider
                    )
                    await self.broadcast({
                        "type": "speech",
                        "kind": "comment_tts",
                        "username": username,
                        "question": raw_text,
                        "answer": "",
                        "audio": audio_uri,
                    })
            except Exception as exc:
                logger.exception("Queue processing error")
                await self.broadcast({
                    "type": "error",
                    "message": f"Gagal memproses komentar: {exc}",
                })
            finally:
                self.queue.task_done()


manager = StreamManager()
