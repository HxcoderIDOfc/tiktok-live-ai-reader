import base64
import io
import edge_tts
import httpx

from app.config import settings


async def _edge_tts_mp3(text: str, voice: str) -> bytes:
    communicate = edge_tts.Communicate(text, voice)
    buffer = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buffer.write(chunk["data"])
    return buffer.getvalue()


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


async def synthesize_speech_base64(
    text: str,
    voice: str = "id-ID-GadisNeural",
    provider: str = "edge",
) -> str:
    """Generate MP3 speech in memory and return a base64 data URI."""
    audio_bytes: bytes
    if provider == "fish_audio":
        try:
            audio_bytes = await _fish_audio_mp3(text)
        except Exception:
            # Fallback ke Edge-TTS jika Fish Audio sedang limit/error
            audio_bytes = await _edge_tts_mp3(text, voice)
    else:
        audio_bytes = await _edge_tts_mp3(text, voice)

    encoded = base64.b64encode(audio_bytes).decode("ascii")
    return f"data:audio/mp3;base64,{encoded}"
