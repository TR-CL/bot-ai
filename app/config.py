from typing import Optional
from typing_extensions import Literal
from pydantic_settings import BaseSettings


class Settings(BaseSettings):

    stage: Literal["dev", "prd"] = "dev"
    odoo_simulation_mode: bool = True

    log_file_path: str = "app.log"

    message_ttl_seconds: int = 60 * 60 * 24 * 30

    app_port: int = 8080
    app_log_level: str = "info"

    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "whatsapp_bot"

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b-instruct-q4_K_M"
    ollama_tool_mode: Literal["native", "fallback"] = "native"

    bot_name: str = "TuRepuestero"

    prompts_path: str = "app/prompts.json"

    llm_provider: str = "ollama"
    llm_concurrency: int = 8  # máx. llamadas LLM simultáneas
    llm_request_timeout_seconds: int = 300
    llm_semaphore_acquire_ms: int = 200  # cuánto espero para entrar a la cola

    google_api_key: str = ""
    google_search_engine_id: str = ""

    class Config:
        env_file = ".env"
        env_prefix = ""


settings = Settings()
