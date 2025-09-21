import logging
from functools import lru_cache
from typing import Any, Dict, List

from fastapi import Depends
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.agent.executor import ToolExecutor
from app.agent.registry import ToolRegistry
from app.config import settings
from app.external.whatsapp_client import WhatsAppClient
from app.llm.ollama_client import OllamaClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.message_repo import MessageRepository
from app.services.whatsapp_service import WhatsAppService
from app.tools.base import ToolInterface
from app.tools.google_search_tool import GoogleSearchTool
from app.tools.odoo_tool import OdooTool
from app.tools.parts_tools import PartsTool
from app.tools.vision_tool import VisionTool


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


@lru_cache(maxsize=1)
def get_whatsapp_client() -> WhatsAppClient:
    """Proporciona una instancia singleton del cliente de WhatsApp."""
    return WhatsAppClient()


# --- Repositories ---


def get_message_repo(db: AsyncIOMotorDatabase = Depends(get_db)) -> MessageRepository:
    return MessageRepository(db)


def get_idempotency_repo(
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> IdempotencyRepository:
    return IdempotencyRepository(db)


# --- Tools ---


@lru_cache(maxsize=1)
def get_all_tools(
    db: AsyncIOMotorDatabase = Depends(get_db),
    whatsapp_client: WhatsAppClient = Depends(get_whatsapp_client),
    llm_client: OllamaClient = Depends(get_llm_client),
) -> List[ToolInterface]:
    """
    Construye y devuelve una lista con todas las instancias de herramientas disponibles.
    Añadir una nueva herramienta es tan simple como añadirla a esta lista.
    """
    return [
        PartsTool(db),
        GoogleSearchTool(
            api_key=settings.google_api_key,
            search_engine_id=settings.google_search_engine_id,
        ),
        OdooTool(),
        VisionTool(whatsapp_client=whatsapp_client, llm_client=llm_client),
    ]


def get_tool_registry(
    tools: List[ToolInterface] = Depends(get_all_tools),
) -> ToolRegistry:
    """
    Construye el registro de herramientas dinámicamente.
    Asocia cada 'nombre de función' con el método 'dispatch' de su herramienta correspondiente.
    """
    registry = {}
    for tool in tools:
        for spec in tool.get_specs():
            tool_name = spec.get("function", {}).get("name")
            if tool_name:
                registry[tool_name] = tool.dispatch
    return registry


def get_tool_executor(
    registry: ToolRegistry = Depends(get_tool_registry),
) -> ToolExecutor:
    return ToolExecutor(registry=registry)


def get_tool_specs(
    tools: List[ToolInterface] = Depends(get_all_tools),
) -> List[Dict[str, Any]]:
    """
    Genera dinámicamente la lista completa de especificaciones
    iterando sobre las herramientas registradas.
    """
    all_specs = []
    for tool in tools:
        all_specs.extend(tool.get_specs())
    return all_specs


# --- Main Service ---


def get_whatsapp_service(
    msg_repo: MessageRepository = Depends(get_message_repo),
    idempotency_repo: IdempotencyRepository = Depends(get_idempotency_repo),
    llm_client: OllamaClient = Depends(get_llm_client),
    tool_executor: ToolExecutor = Depends(get_tool_executor),
    tool_specs: list = Depends(get_tool_specs),
    whatsapp_client: WhatsAppClient = Depends(get_whatsapp_client),
) -> WhatsAppService:
    return WhatsAppService(
        msg_repo=msg_repo,
        idempotency_repo=idempotency_repo,
        llm_client=llm_client,
        tool_executor=tool_executor,
        tool_specs=tool_specs,
        whatsapp_client=whatsapp_client,
    )
