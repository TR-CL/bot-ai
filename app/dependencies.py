from functools import lru_cache
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from fastapi import Depends

from app.agent.registry import ToolRegistry

from .config import settings
from .llm.ollama_client import OllamaClient
from .repositories.message_repo import MessageRepository
from .repositories.idempotency_repo import IdempotencyRepository

# Herramientas
from .tools.parts_tools import PartsTool, DETAILS_SEARCH_TOOL_SPEC, OEM_SEARCH_TOOL_SPEC
from .tools.google_search_tool import GOOGLE_SEARCH_TOOL_SPEC, GoogleSearchTool
from .tools.odoo_tool import ODOO_LEAD_TOOL_SPEC, OdooTool

# Arquitectura del Agente
from .agent.planner import PlannerService
from .agent.executor import ToolExecutor
from .agent.orchestrator import AgentOrchestrator

# Servicios
from .services.whatsapp_service import WhatsAppService
from .services.data_extraction_service import (
    DataExtractionService,
)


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


# --- Componentes de la Arquitectura del Agente ---


@lru_cache(maxsize=1)
def get_tool_specs() -> list:
    """Provee la lista de especificaciones JSON de las herramientas."""
    return [
        DETAILS_SEARCH_TOOL_SPEC,
        OEM_SEARCH_TOOL_SPEC,
        GOOGLE_SEARCH_TOOL_SPEC,
        ODOO_LEAD_TOOL_SPEC,
    ]


def get_planner_service(
    llm_client: OllamaClient = Depends(get_llm_client),
) -> PlannerService:
    return PlannerService(llm_client=llm_client)


def get_tool_registry(
    parts_tool: PartsTool = Depends(get_parts_tool),
    google_tool: GoogleSearchTool = Depends(get_google_search_tool),
    odoo_tool: OdooTool = Depends(get_odoo_tool),
) -> ToolRegistry:
    """
    Construye y devuelve el registro central de herramientas.
    Este es el único lugar que necesita saber sobre las implementaciones específicas.
    """
    return {
        "search_parts_by_details": parts_tool.dispatch,
        "search_parts_by_oem": parts_tool.dispatch,
        "search_google_for_oem": google_tool.dispatch,
        "create_odoo_lead": odoo_tool.dispatch,
    }


def get_tool_executor(
    registry: ToolRegistry = Depends(get_tool_registry),
) -> ToolExecutor:
    return ToolExecutor(registry=registry)


def get_agent_orchestrator(
    planner: PlannerService = Depends(get_planner_service),
    executor: ToolExecutor = Depends(get_tool_executor),
    tool_specs: list = Depends(get_tool_specs),
) -> AgentOrchestrator:
    return AgentOrchestrator(planner=planner, executor=executor, tools_specs=tool_specs)


# --- Main Service ---


def get_data_extraction_service(
    llm_client: OllamaClient = Depends(get_llm_client),
) -> DataExtractionService:
    return DataExtractionService(llm_client=llm_client)


def get_whatsapp_service(
    msg_repo: MessageRepository = Depends(get_message_repo),
    idempotency_repo: IdempotencyRepository = Depends(get_idempotency_repo),
    orchestrator: AgentOrchestrator = Depends(get_agent_orchestrator),
    extraction_service: DataExtractionService = Depends(get_data_extraction_service),
) -> WhatsAppService:
    """
    Construye el WhatsAppService con su única dependencia principal ahora: el orquestador.
    """
    return WhatsAppService(
        msg_repo=msg_repo,
        idempotency_repo=idempotency_repo,
        orchestrator=orchestrator,
        extraction_service=extraction_service,  # Pasamos el servicio de extracción
    )
