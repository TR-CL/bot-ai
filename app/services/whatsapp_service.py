import logging
from typing import Any, Dict, List, Tuple, Optional
import re
import json

import httpx

from app.decorators import idempotency_check, retry_on_exception, log_execution
from app.llm.base import LLMClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage
from app.tools.google_search_tool import GOOGLE_SEARCH_TOOL_SPEC, GoogleSearchTool
from ..tools.odoo_tool import OdooTool
from ..repositories.message_repo import MessageRepository
from ..tools.parts_tools import (
    DETAILS_SEARCH_TOOL_SPEC,
    OEM_SEARCH_TOOL_SPEC,
    PartsTool,
)
from ..utils.prompt_loader import (
    get_system_prompt,
    get_bot_responses,
    get_data_extraction_prompt,
)
from ..context import session_id_var


class WhatsAppService:
    """
    Orquesta el flujo de mensajes de WhatsApp, gestionando el historial,
    la lógica de negocio y la interacción con el LLM y las herramientas.
    """

    HISTORY_LIMIT: int = 20

    def __init__(
        self,
        msg_repo: MessageRepository,
        idempotency_repo: IdempotencyRepository,
        parts_tool: PartsTool,
        google_search_tool: GoogleSearchTool,
        odoo_tool: OdooTool,
        llm: LLMClient,
    ):
        self.msg_repo = msg_repo
        self.idempotency_repo = idempotency_repo
        self.parts_tool = parts_tool
        self.google_search_tool = google_search_tool
        self.odoo_tool = odoo_tool
        self.llm = llm
        self.log = logging.getLogger("app.services.whatsapp")

        self._tools: List[Dict[str, Any]] = [
            DETAILS_SEARCH_TOOL_SPEC,
            OEM_SEARCH_TOOL_SPEC,
            GOOGLE_SEARCH_TOOL_SPEC,
            odoo_tool.get_spec(),
        ]

    def _filter_args(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        try:
            spec = next(
                t for t in self._tools if t.get("function", {}).get("name") == name
            )
            allowed = set((spec["function"]["parameters"]["properties"] or {}).keys())
            return {k: v for k, v in (arguments or {}).items() if k in allowed}
        except StopIteration:
            return arguments or {}

    def _should_force_parts_search(self, text: str) -> bool:
        if not text:
            return False
        keywords = [
            "correa",
            "distribución",
            "bomba",
            "pastilla",
            "filtro",
            "válvula",
            "embrague",
            "amortiguador",
            "kit",
        ]
        has_part = any(k in text.lower() for k in keywords)
        has_year = re.search(r"\b(19|20)\d{2}\b", text) is not None
        return has_part and has_year

    def _render_parts_list(
        self, parts: List[Dict[str, Any]], ctx: Dict[str, Any]
    ) -> str:
        vm = " ".join(
            [
                str(v)
                for v in [
                    ctx.get("vehicle_brand"),
                    ctx.get("vehicle_model"),
                    ctx.get("vehicle_year"),
                    ctx.get("engine"),
                ]
                if v
            ]
        ).strip()
        head = f"Opciones para **{vm}**:" if vm else "Opciones encontradas:"
        if not parts:
            return (
                f"No encontré resultados exactos para {vm}. "
                "¿Te derivo a un ejecutivo para confirmarlo y cotizar? 📞"
            )
        lines = [head]
        for p in (parts or [])[:4]:
            brand = p.get("brand") or p.get("provider") or "Genérico"
            name = p.get("description") or p.get("name") or p.get("title") or "Repuesto"
            oem = p.get("oem") or p.get("code") or ""
            lines.append(f"• **{name}** – {brand}{f' ({oem})' if oem else ''}")
        lines.append("¿Quieres que coticemos alguna? 💸")
        return "\n".join(lines)

    def _steps_contain_tool(self, steps: Optional[List[Dict[str, Any]]]) -> bool:
        """
        Versión mejorada: Revisa de forma recursiva si los pasos de debug
        contienen evidencia de una ejecución de herramienta.
        """
        if not steps:
            return False

        # Convierte los steps a una única cadena de texto JSON para una búsqueda simple.
        # Esto es más robusto que iterar sobre una estructura que puede cambiar.
        try:
            steps_str = json.dumps(steps)
        except (TypeError, ValueError):
            steps_str = str(steps)

        # Buscamos nombres de herramientas o eventos clave en la cadena.
        tool_names_or_events = [
            # Nombres de herramientas
            "search_parts_by_details",
            "search_parts_by_oem",
            "search_google_for_oem",
            "create_odoo_lead",
            # Eventos o claves que indican una llamada
            "tool_execution",
            "tool_calls",
            "tool_dispatch",
        ]

        return any(keyword in steps_str for keyword in tool_names_or_events)

    async def _tool_dispatcher(self, name: str, arguments: Dict[str, Any]) -> Any:
        self.log.info(
            {"event": "tool_dispatch.received", "name": name, "args": arguments}
        )
        arguments = self._filter_args(name, arguments)
        if name in ("search_parts_by_details", "search_parts_by_oem"):
            return await self.parts_tool.dispatch(name, arguments)
        if name == "search_google_for_oem":
            return await self.google_search_tool.dispatch(name, arguments)
        if name == "create_odoo_lead":
            arguments["customer_phone"] = arguments.get("customer_phone", "N/A")
            return await self.odoo_tool.dispatch(name, arguments)
        self.log.error({"event": "tool_dispatch.unknown", "name": name})
        return {"error": f"Herramienta desconocida: {name}"}

    @retry_on_exception(max_retries=3)
    async def _process_llm_interaction(
        self, messages: List[Dict[str, Any]]
    ) -> Tuple[str, List[Dict[str, Any]]]:
        return await self.llm.chat_with_tools(
            messages, self._tools, self._tool_dispatcher
        )

    @idempotency_check
    @log_execution  # Aplicamos el decorador para loggear entrada y salida
    async def handle_incoming_message(self, message: WhatsAppMessage) -> Dict[str, Any]:
        wa_id = message.from_number
        body = message.text.body.strip()
        session_id = wa_id

        session_token = session_id_var.set(session_id)

        try:
            await self.msg_repo.append_message(
                session_id, "user", body, raw=message.model_dump()
            )

            history_docs = await self.msg_repo.get_thread(
                session_id, limit=self.HISTORY_LIMIT
            )
            system_prompt = get_system_prompt()
            messages: List[Dict[str, Any]] = [
                {"role": "system", "content": system_prompt}
            ]
            for doc in history_docs:
                messages.append({"role": doc["role"], "content": doc["content"]})
            self.log.info({"event": "history.built", "message_count": len(messages)})

            assistant_text: Optional[str]
            debug_info: Dict[str, Any] = {}
            try:
                assistant_text, debug_steps = await self._process_llm_interaction(
                    messages
                )
                debug_info = {"steps": debug_steps}
            except httpx.TimeoutException:
                self.log.error("LLM interaction timed out after all retries.")
                responses = get_bot_responses()
                assistant_text = responses.get(
                    "error_after_retries_user", "Ocurrió un error."
                )
                debug_info = {"error": "Timeout after max retries"}
            except Exception as e:
                self.log.exception(
                    "An unexpected error occurred during LLM interaction."
                )
                assistant_text = "Lo siento, ocurrió un error inesperado. Mi equipo ya fue notificado."
                debug_info = {"error": str(e)}

            try:
                should_force_search = self._should_force_parts_search(body)
                has_no_tool_calls = not self._steps_contain_tool(
                    debug_info.get("steps")
                )
                if should_force_search and has_no_tool_calls:
                    self.log.info(
                        {
                            "event": "fallback.triggered",
                            "reason": "Forcing parts search",
                        }
                    )
                    extraction_prompt = get_data_extraction_prompt()
                    extracted_data = await self.llm.extract_data_from_text(
                        body, extraction_prompt
                    )
                    args = {
                        k: v
                        for k, v in extracted_data.items()
                        if v is not None and v != ""
                    }
                    if not args:
                        self.log.warning({"event": "fallback.no_args_extracted"})
                    else:
                        self.log.info(
                            {"event": "fallback.args_extracted", "args": args}
                        )
                        parts = await self.parts_tool.search_intelligent(**args)
                        assistant_text = self._render_parts_list(parts, args)
                        debug_info["fallback_forced"] = True
                        debug_info["fallback_args"] = args
            except Exception as e:
                self.log.exception("Fallback parts search failed")
                debug_info["fallback_error"] = str(e)

            await self.msg_repo.append_message(
                session_id, "assistant", assistant_text or ""
            )

            reply_payload = {
                "messaging_product": "whatsapp",
                "to": wa_id,
                "type": "text",
                "text": {"body": assistant_text},
            }
            return {"ok": True, "reply": reply_payload, "debug": debug_info}
        finally:
            session_id_var.reset(session_token)
