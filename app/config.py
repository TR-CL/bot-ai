from typing import Optional
from typing_extensions import Literal
from pydantic_settings import BaseSettings


class Settings(BaseSettings):

    stage: Literal["dev", "prd"] = "dev"

    log_file_path: str = "app.log"

    message_ttl_seconds: int = 60 * 60 * 24 * 30

    app_port: int = 8000
    app_log_level: str = "info"

    bot_name: str = "TuRepuestero"
    prompts_path: str = "app/prompts.json"

    # MongoDB settings
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "whatsapp_bot"

    # ollama / LLM settings
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b-instruct-q4_K_M"
    ollama_tool_mode: Literal["native", "fallback"] = "native"
    ollama_vision_model: str = "qwen2:7b-chat-v1.5-q4_K_M"

    llm_provider: str = "ollama"
    llm_concurrency: int = 8  # máx. llamadas LLM simultáneas
    llm_request_timeout_seconds: int = 300
    llm_semaphore_acquire_ms: int = 200  # cuánto espero para entrar a la cola

    # Google Custom Search settings
    google_api_key: str = ""
    google_search_engine_id: str = ""

    # WhatsApp settings
    whatsapp_verify_token: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_simulation_mode: bool = True

    # Odoo settings
    odoo_url: Optional[str] = None
    odoo_db: Optional[str] = None
    odoo_username: Optional[str] = None
    odoo_password: Optional[str] = None
    odoo_simulation_mode: bool = True

    class Config:
        env_file = ".env"
        env_prefix = ""


settings = Settings()
