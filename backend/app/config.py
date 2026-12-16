from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# .env lives in the project root (voiceledger/.env)
ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://voiceledger:voiceledger@localhost:5433/voiceledger"
    allowed_origins: str = "http://localhost:3000"
    gemini_api_key: str = ""

    # Speech to text
    whisper_model_size: str = "small"  # tiny / base / small / medium
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    max_upload_mb: int = 25
    use_asr_hint: bool = False  # product-name hint made Hindi output worse in tests

    # Extraction
    gemini_model: str = "gemini-3.5-flash"  # check with: python -m app.list_models
    gemini_fallback_model: str = ""  # used only when the main model is overloaded (503/429/...)
    gemini_timeout_seconds: int = 60

    # Optional: any OpenAI-compatible provider (Groq, xAI, OpenAI...) instead of Gemini
    llm_provider: str = "gemini"  # "gemini" or "openai_compatible"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_fallback_model: str = ""
    llm_json_mode: str = "json_object"  # or "json_schema"

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


settings = Settings()
