import json
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # App
    environment: str = "development"
    secret_key: str = "change-me-in-production"
    # Stored as a plain string: pydantic-settings JSON-decodes list-typed env vars,
    # which breaks the comma-separated form used in .env. Use `cors_origins_list`.
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # Plugins
    parser_plugin: str = "pymupdf"
    # How extracted text becomes options: auto | layout | heuristic | llm  (see README)
    structurer: str = "auto"
    llm_plugin: str = "ollama"

    # Infrastructure
    redis_url: str = "redis://localhost:6379/0"
    chroma_url: str = "http://localhost:8001"
    database_url: str = "sqlite:////app/data/jumpchain.db"

    # Storage
    storage_path: str = "/app/storage"
    uploads_path: str = "/app/storage/uploads"
    docs_path: str = "/app/storage/docs"
    images_path: str = "/app/storage/images"

    # LLM API keys
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    qwen_api_key: str = ""
    deepseek_api_key: str = ""
    llama_parse_api_key: str = ""

    # Gemini (official google-genai SDK)
    gemini_model: str = "gemini-3.8-flash"
    gemini_embed_model: str = "gemini-embedding-001"

    # Ollama
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_model: str = "llama3"
    ollama_embed_model: str = "nomic-embed-text"      # `ollama pull nomic-embed-text`; used for RAG embeddings
    ollama_vision_model: str = "llama3.2-vision"     # used for structurer=vision

    # Redis cache TTL (seconds)
    doc_cache_ttl: int = 3600

    @property
    def cors_origins_list(self) -> list[str]:
        """Accepts 'a,b,c' or a JSON list '["a","b"]'."""
        raw = self.cors_origins.strip()
        if raw.startswith("["):
            try:
                return [str(o).strip() for o in json.loads(raw) if str(o).strip()]
            except json.JSONDecodeError:
                pass
        return [o.strip() for o in raw.split(",") if o.strip()]

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
