import logging
from typing import Any, Dict

import httpx

from app.decorators.idempotency import idempotency_check
from app.decorators.retries import retry_on_exception
from app.llm.base import LLMClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.tools.google_search_tool import GOOGLE_SEARCH_TOOL_SPEC, GoogleSearchTool
from ..config import settings
from ..repositories.message_repo import MessageRepository
from ..tools.parts_tools import (
    DETAILS_SEARCH_TOOL_SPEC,
    OEM_SEARCH_TOOL_SPEC,
    PartsTool,
)
from ..llm.ollama_client import OllamaClient
from ..utils.prompt_loader import (
    _loader as prompts,
)


def get_llm_client() -> LLMClient:
    """Factory para instanciar el cliente LLM correcto."""
    provider = settings.llm_provider.lower()
    if provider == "ollama":
        return OllamaClient()
    else:
        raise ValueError(f"Proveedor de LLM no soportado: {provider}")


class WhatsAppService:
    def __init__(self, db):
        self.db = db
        self.msg_repo = MessageRepository(db)
        self.idempotency_repo = IdempotencyRepository(db)
        self.parts_tool = PartsTool(db)
        self.google_search_tool = GoogleSearchTool(
            api_key=settings.google_api_key,
            search_engine_id=settings.google_search_engine_id,
        )
        self.llm = get_llm_client()
        self.log = logging.getLogger("app.services.whatsapp")

    async def ensure_ready(self):
        await self.parts_tool.ensure_indexes()

    async def _tool_dispatcher(self, name: str, arguments: Dict[str, Any]):
        """
        Despachador central que recibe la llamada del LLM y la dirige
        a la herramienta correcta.
        """
        self.log.info(
            {"event": "tool_dispatch.received", "name": name, "args": arguments}
        )
        if name in ("search_parts_by_details", "search_parts_by_oem"):
            return await self.parts_tool.dispatch(name, arguments)
        elif name == "search_google_for_oem":
            return await self.google_search_tool.dispatch(name, arguments)
        else:
            self.log.error(f"Se intentó llamar a una herramienta desconocida: {name}")
            return {"error": f"Herramienta desconocida: {name}"}

    @retry_on_exception(max_retries=3)
    async def _process_llm_interaction(self, messages):
        """Función interna que maneja la lógica del LLM."""
        tools = [
            DETAILS_SEARCH_TOOL_SPEC,
            OEM_SEARCH_TOOL_SPEC,
            GOOGLE_SEARCH_TOOL_SPEC,
        ]
        text, debug = await self.llm.chat_with_tools(
            messages,
            tools,
            self._tool_dispatcher,
        )
        return text, debug

    @idempotency_check
    async def handle_incoming_message(
        self, whatsapp_msg: Dict[str, Any]
    ) -> Dict[str, Any]:
        assistant_text = None
        debug_info = {}
        # Extraer datos mínimos
        wa_id = whatsapp_msg.get("from_") or whatsapp_msg.get("from") or "unknown"
        body = whatsapp_msg.get("text", {}).get("body", "").strip()
        session_id = wa_id

        # Guardar mensaje entrante
        self.log.info({"event": "wa.incoming", "wa_id": wa_id, "body": body})
        await self.msg_repo.append_message(session_id, "user", body, raw=whatsapp_msg)

        # Construcción del historial
        history_docs = await self.msg_repo.get_thread(session_id, limit=20)
        system_prompt = prompts.get("system_prompt")
        messages = [{"role": "system", "content": system_prompt}]
        for doc in history_docs:
            messages.append({"role": doc["role"], "content": doc["content"]})

        # Llamada al LLM
        try:
            assistant_text, debug_info = await self._process_llm_interaction(messages)

        except httpx.TimeoutException:
            self.log.error("LLM interaction failed after all retries.")
            responses = prompts.get("bot_responses", {})
            assistant_text = responses.get(
                "error_after_retries_user", "Ocurrió un error."
            )
            debug_info = {"error": "Timeout after max retries"}

        # Guardar respuesta y devolver
        await self.msg_repo.append_message(
            session_id, "assistant", assistant_text or ""
        )
        self.log.info(
            {
                "event": "wa.reply",
                "wa_id": wa_id,
                "body": assistant_text,
                "len": len(assistant_text or ""),
            }
        )
        fake_outgoing = {
            "messaging_product": "whatsapp",
            "to": wa_id,
            "type": "text",
            "text": {"body": assistant_text},
        }
        return {"ok": True, "reply": fake_outgoing, "debug": debug_info}
