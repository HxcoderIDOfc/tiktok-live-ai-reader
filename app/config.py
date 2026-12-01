from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ai_base_url: str = "https://ciora.id/v1"
    ai_api_key: str = ""
    ai_model: str = "free/openrouter"
    ai_fallback_model: str = "ciora-ai-free"

    euler_api_key: str = ""
    default_tiktok_username: str = ""
    # Optional: Secret untuk webhook TikFinity
    webhook_secret: str = ""
    default_tts_provider: str = "fish_audio"
    tts_model: str = "fish-audio/s2.1-pro-free"
    default_voice: str = "id-ID-GadisNeural"


settings = Settings()
