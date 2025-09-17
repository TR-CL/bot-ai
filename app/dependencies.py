from functools import lru_cache
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from fastapi import Depends

from .config import settings
from .llm.ollama_client import OllamaClient
from .repositories.message_repo import MessageRepository
from .repositories.idempotency_repo import IdempotencyRepository
from .tools.parts_tools import PartsTool
from .tools.google_search_tool import GoogleSearchTool
from .tools.odoo_tool import OdooTool
from .services.whatsapp_service import WhatsAppService

# Use lru_cache to ensure these functions are called only once,
# creating singleton-like instances for the application lifecycle.


@lru_cache(maxsize=1)
def get_motor_client() -> AsyncIOMotorClient:
    """Provides a singleton instance of the MongoDB client."""
    return AsyncIOMotorClient(settings.mongo_uri)


def get_db() -> AsyncIOMotorDatabase:
    """Dependency to get the database instance from the client."""
    client = get_motor_client()
    return client[settings.mongo_db]


@lru_cache(maxsize=1)
def get_llm_client() -> OllamaClient:
    """Provides a singleton instance of the Ollama client."""
    return OllamaClient()


# --- Repositories ---


def get_message_repo(db: AsyncIOMotorDatabase = Depends(get_db)) -> MessageRepository:
    return MessageRepository(db)


def get_idempotency_repo(
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> IdempotencyRepository:
    return IdempotencyRepository(db)


# --- Tools ---


def get_parts_tool(db: AsyncIOMotorDatabase = Depends(get_db)) -> PartsTool:
    return PartsTool(db)


@lru_cache(maxsize=1)
def get_google_search_tool() -> GoogleSearchTool:
    return GoogleSearchTool(
        api_key=settings.google_api_key,
        search_engine_id=settings.google_search_engine_id,
    )


@lru_cache(maxsize=1)
def get_odoo_tool() -> OdooTool:
    return OdooTool()


# --- Main Service ---


def get_whatsapp_service(
    msg_repo: MessageRepository = Depends(get_message_repo),
    idempotency_repo: IdempotencyRepository = Depends(get_idempotency_repo),
    parts_tool: PartsTool = Depends(get_parts_tool),
    google_tool: GoogleSearchTool = Depends(get_google_search_tool),
    odoo_tool: OdooTool = Depends(get_odoo_tool),
    llm_client: OllamaClient = Depends(get_llm_client),
) -> WhatsAppService:
    """
    This is the core dependency provider. It constructs the WhatsAppService
    by injecting all its required dependencies, which are themselves resolved by FastAPI.
    """
    return WhatsAppService(
        msg_repo=msg_repo,
        idempotency_repo=idempotency_repo,
        parts_tool=parts_tool,
        google_search_tool=google_tool,
        odoo_tool=odoo_tool,
        llm=llm_client,
    )
