import logging
from functools import lru_cache
from typing import Any, Dict, List

from fastapi import Depends
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.agent.components.fallback_cascade import FallbackCascade
from app.agent.components.planner import Planner
from app.agent.components.responder import Responder
from app.agent.components.tool_runner import ToolRunner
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

# --- Dependencias de bajo nivel (DB, Clientes) ---


@lru_cache(maxsize=1)
def get_motor_client() -> AsyncIOMotorClient:
    return AsyncIOMotorClient(settings.mongo_uri)


def get_db() -> AsyncIOMotorDatabase:
    client = get_motor_client()
    return client[settings.mongo_db]


@lru_cache(maxsize=1)
def get_llm_client() -> OllamaClient:
    return OllamaClient()


@lru_cache(maxsize=1)
def get_whatsapp_client() -> WhatsAppClient:
    return WhatsAppClient()


# --- Repositorios ---


def get_message_repo(db: AsyncIOMotorDatabase = Depends(get_db)) -> MessageRepository:
    return MessageRepository(db)


def get_idempotency_repo(
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> IdempotencyRepository:
    return IdempotencyRepository(db)


# --- Construcción y Registro de Herramientas ---


@lru_cache(maxsize=1)
def get_all_tools(
    db: AsyncIOMotorDatabase = Depends(get_db),
    whatsapp_client: WhatsAppClient = Depends(get_whatsapp_client),
    llm_client: OllamaClient = Depends(get_llm_client),
) -> List[ToolInterface]:
    """Construye y devuelve una lista con todas las instancias de herramientas."""
    return [
        PartsTool(db),
        GoogleSearchTool(
            api_key=settings.google_api_key,
            search_engine_id=settings.google_search_engine_id,
        ),
        OdooTool(),
        VisionTool(whatsapp_client=whatsapp_client, llm_client=llm_client),
    ]


def get_tool_specs(
    tools: List[ToolInterface] = Depends(get_all_tools),
) -> List[Dict[str, Any]]:
    """Genera la lista completa de especificaciones de las herramientas."""
    all_specs = []
    for tool in tools:
        all_specs.extend(tool.get_specs())
    return all_specs


def get_tool_registry(
    tools: List[ToolInterface] = Depends(get_all_tools),
) -> ToolRegistry:
    """Crea el registro que mapea nombres de herramientas a sus funciones."""
    registry = {}
    for tool in tools:
        for spec in tool.get_specs():
            tool_name = spec.get("function", {}).get("name")
            if tool_name:
                registry[tool_name] = tool.dispatch
    return registry


# --- Inyección de los Componentes del Agente ---


def get_planner(
    llm_client: OllamaClient = Depends(get_llm_client),
    tool_specs: list = Depends(get_tool_specs),
) -> Planner:
    return Planner(llm_client=llm_client, tool_specs=tool_specs)


def get_tool_runner(
    registry: ToolRegistry = Depends(get_tool_registry),
) -> ToolRunner:
    return ToolRunner(registry=registry)


def get_responder(llm_client: OllamaClient = Depends(get_llm_client)) -> Responder:
    return Responder(llm_client=llm_client)


def get_fallback_cascade(
    llm_client: OllamaClient = Depends(get_llm_client),
) -> FallbackCascade:
    return FallbackCascade(llm_client=llm_client)


# --- Inyección del Servicio Principal (Orquestador) ---


def get_whatsapp_service(
    msg_repo: MessageRepository = Depends(get_message_repo),
    idempotency_repo: IdempotencyRepository = Depends(get_idempotency_repo),
    whatsapp_client: WhatsAppClient = Depends(get_whatsapp_client),
    planner: Planner = Depends(get_planner),
    tool_runner: ToolRunner = Depends(get_tool_runner),
    responder: Responder = Depends(get_responder),
    fallback_cascade: FallbackCascade = Depends(get_fallback_cascade),
) -> WhatsAppService:
    """
    Construye el servicio principal inyectando todos los nuevos componentes.
    """
    return WhatsAppService(
        msg_repo=msg_repo,
        idempotency_repo=idempotency_repo,
        whatsapp_client=whatsapp_client,
        planner=planner,
        tool_runner=tool_runner,
        responder=responder,
        fallback_cascade=fallback_cascade,
    )
