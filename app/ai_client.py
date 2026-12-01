import re
import httpx
from app.config import settings

SYSTEM_PROMPT = (
    "Kamu adalah asisten AI ramah untuk live streaming TikTok. "
    "Jawab pertanyaan penonton dengan bahasa Indonesia yang santai, natural, dan jelas "
    "karena jawabanmu akan langsung dibacakan oleh suara TTS. "
    "Maksimal 2 sampai 3 kalimat singkat. "
    "Jangan gunakan format markdown seperti bintang (**), pagar (#), bullet list, atau emoji berlebihan."
)


def _clean_for_tts(text: str) -> str:
    """Remove markdown symbols and extra whitespace so TTS reads naturally."""
    text = re.sub(r"[*_`#~>|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


async def _call_model(client: httpx.AsyncClient, model: str, username: str, question: str) -> str:
    url = f"{settings.ai_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.ai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Penonton @{username} bertanya: {question}"},
        ],
        # Reasoning models consume tokens in reasoning_content before final content.
        "max_tokens": 1200,
    }
    resp = await client.post(url, headers=headers, json=payload)
    resp.raise_for_status()
    data = resp.json()
    content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    return _clean_for_tts(content)


async def ask_ai(username: str, question: str) -> str:
    """Ask the configured AI model with automatic fallback."""
    if not settings.ai_api_key:
        raise RuntimeError("AI_API_KEY belum diisi di environment variables.")

    models = [settings.ai_model]
    if settings.ai_fallback_model and settings.ai_fallback_model != settings.ai_model:
        models.append(settings.ai_fallback_model)

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=40.0) as client:
        for model in models:
            try:
                reply = await _call_model(client, model, username, question)
                if reply:
                    return reply
            except Exception as exc:
                last_error = exc
                continue

    raise RuntimeError(f"Semua model AI gagal merespons: {last_error}")
