import asyncio
import base64
import io
import edge_tts
import httpx
from gtts import gTTS

from app.config import settings


async def _edge_tts_mp3(text: str, voice: str) -> bytes:
    communicate = edge_tts.Communicate(text, voice)
    buffer = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buffer.write(chunk["data"])
    data = buffer.getvalue()
    if not data:
        raise RuntimeError("Edge-TTS menghasilkan audio kosong.")
    return data


async def _fish_audio_mp3(text: str) -> bytes:
    if not settings.ai_api_key:
        raise RuntimeError("AI_API_KEY belum diisi untuk Fish Audio TTS.")
    url = f"{settings.ai_base_url.rstrip('/')}/audio/speech"
    headers = {
        "Authorization": f"Bearer {settings.ai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.tts_model,
        "input": text,
        "voice": "alloy",
        "response_format": "mp3",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content


def _gtts_mp3_sync(text: str) -> bytes:
    buffer = io.BytesIO()
    tts = gTTS(text=text, lang="id")
    tts.write_to_fp(buffer)
    return buffer.getvalue()


async def _gtts_mp3(text: str) -> bytes:
    return await asyncio.to_thread(_gtts_mp3_sync, text)


async def synthesize_speech_base64(
    text: str,
    voice: str = "id-ID-GadisNeural",
    provider: str = "fish_audio",
) -> str:
    """Generate MP3 speech in memory with automatic fallback across providers."""
    if provider == "gtts":
        order = ["gtts", "fish_audio", "edge"]
    elif provider == "edge":
        order = ["edge", "fish_audio", "gtts"]
    else:
        order = ["fish_audio", "gtts", "edge"]

    last_err: Exception | None = None
    for p in order:
        try:
            if p == "fish_audio":
                audio_bytes = await _fish_audio_mp3(text)
            elif p == "gtts":
                audio_bytes = await _gtts_mp3(text)
            else:
                audio_bytes = await _edge_tts_mp3(text, voice)
            encoded = base64.b64encode(audio_bytes).decode("ascii")
            return f"data:audio/mp3;base64,{encoded}"
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Semua mesin TTS gagal: {last_err}")
