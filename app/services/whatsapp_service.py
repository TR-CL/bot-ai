import logging
from typing import Any, Dict, List, Tuple, Optional
import re
import json

import httpx

from app.decorators.idempotency import idempotency_check
from app.decorators.retries import retry_on_exception
from app.llm.base import LLMClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage
from app.tools.google_search_tool import GoogleSearchTool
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
)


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

        # Congela la lista de especificaciones de herramientas una sola vez
        self._tools: List[Dict[str, Any]] = [
            DETAILS_SEARCH_TOOL_SPEC,
            OEM_SEARCH_TOOL_SPEC,
            google_search_tool.get_spec(),
            odoo_tool.get_spec(),
        ]

    def _filter_args(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Deja pasar solo los argumentos definidos en el schema de la tool (self._tools).
        Evita que el LLM 'se invente' parámetros no soportados por tu implementación.
        """
        try:
            spec = next(
                t for t in self._tools if t.get("function", {}).get("name") == name
            )
            allowed = set((spec["function"]["parameters"]["properties"] or {}).keys())
            return {k: v for k, v in (arguments or {}).items() if k in allowed}
        except StopIteration:
            return arguments or {}

    def _should_force_parts_search(self, text: str) -> bool:
        """
        Regla mínima: si el usuario menciona una pieza conocida y un año (YYYY),
        forzamos una búsqueda aunque el modelo no haya emitido tool-call.
        """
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

    def _extract_parts_args(self, text: str) -> Dict[str, Any]:
        """
        Extrae argumentos básicos desde texto libre (best-effort, MVP).
        """
        m_year = re.search(r"\b((19|20)\d{2})\b", text or "")
        year = int(m_year.group(1)) if m_year else None
        m_engine = re.search(r"\b([A-Z0-9]{3,6})\b", text or "")  # e.g., G4GC, EJ255
        engine = m_engine.group(1) if m_engine else None
        m_brand_model = re.search(
            r"(hyundai|toyota|chevrolet|kia|nissan|mazda|honda|ford|volkswagen|subaru|peugeot|renault)\s+([a-z0-9\-]+)",
            text or "",
            re.I,
        )
        brand = m_brand_model.group(1).title() if m_brand_model else None
        model = m_brand_model.group(2).title() if m_brand_model else None
        m_part = re.search(
            r"(correa(?:\s+de\s+distribuci[oó]n)?|bomba(?:\s+de\s+agua)?|pastillas?|filtro(?:\s+\w+)?|v[aá]lvula(?:\s+\w+)?|kit\s+embrague|amortiguador(?:es)?)",
            text or "",
            re.I,
        )
        part_desc = m_part.group(0) if m_part else None
        return {
            "part_description": part_desc,
            "vehicle_brand": brand,
            "vehicle_model": model,
            "vehicle_year": year,
            "engine": engine,
            "limit": 8,
        }

    def _render_parts_list(
        self, parts: List[Dict[str, Any]], ctx: Dict[str, Any]
    ) -> str:
        """
        Render simple de 2–4 opciones. Ajusta a tu estructura real.
        """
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
        Heurística: detecta si en los pasos de debug hubo llamada real a alguna tool.
        Soporta distintos formatos de auditoría sin acoplarse al cliente LLM.
        """
        if not steps:
            return False
        tool_names = {
            "search_parts_by_details",
            "search_parts_by_oem",
            "search_google_for_oem",
            "create_odoo_lead",
        }
        for s in steps:
            if not isinstance(s, dict):
                continue
            name = (
                s.get("name") or s.get("tool") or (s.get("function") or {}).get("name")
            )
            event = str(s.get("event", ""))
            if name in tool_names:
                return True
            if "tool" in event or "tool_call" in event or event.startswith("tool."):
                return True
        return False

    async def _tool_dispatcher(self, name: str, arguments: Dict[str, Any]) -> Any:
        """Redirige una llamada de herramienta a su ejecutor correspondiente."""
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
        """Wrapper con reintentos para la llamada al LLM."""
        return await self.llm.chat_with_tools(
            messages,
            self._tools,
            self._tool_dispatcher,
        )

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage) -> Dict[str, Any]:
        """
        Punto de entrada principal para procesar un nuevo mensaje de WhatsApp.
        """
        wa_id = message.from_number
        body = message.text.body.strip()
        session_id = wa_id

        self.log.info({"event": "wa.incoming", "wa_id": wa_id, "body": body})

        # 1. Guardar el mensaje entrante del usuario
        await self.msg_repo.append_message(
            session_id, "user", body, raw=message.model_dump()
        )

        # 2. Construir el historial de conversación para el LLM
        history_docs = await self.msg_repo.get_thread(
            session_id, limit=self.HISTORY_LIMIT
        )
        system_prompt = get_system_prompt()
        messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for doc in history_docs:
            messages.append({"role": doc["role"], "content": doc["content"]})

        # 3. Procesar la interacción con el LLM y las herramientas
        assistant_text: Optional[str]
        debug_info: Dict[str, Any] = {}
        try:
            assistant_text, debug_steps = await self._process_llm_interaction(messages)
            debug_info = {"steps": debug_steps}
        except httpx.TimeoutException:
            self.log.error("LLM interaction timed out after all retries.")
            responses = get_bot_responses()
            assistant_text = responses.get(
                "error_after_retries_user", "Ocurrió un error."
            )
            debug_info = {"error": "Timeout after max retries"}
        except Exception as e:
            self.log.exception("An unexpected error occurred during LLM interaction.")
            assistant_text = (
                "Lo siento, ocurrió un error inesperado. Mi equipo ya fue notificado."
            )
            debug_info = {"error": str(e)}

        # 4. Fallback MVP: si el modelo NO ejecutó tools pero el texto alcanza para buscar,
        #    fuerza búsqueda real y genera una lista *real* para el usuario.
        try:
            if self._should_force_parts_search(body) and not self._steps_contain_tool(
                debug_info.get("steps")
            ):
                args = {
                    k: v
                    for k, v in self._extract_parts_args(body).items()
                    if v is not None
                }
                parts = await self.parts_tool.search_intelligent(**args)
                assistant_text = self._render_parts_list(parts, args)
                debug_info["fallback_forced"] = True
                debug_info["fallback_args"] = args
        except Exception as e:
            # No dejes caer la conversación por el fallback
            self.log.exception("Fallback parts search failed")
            debug_info["fallback_error"] = str(e)

        # 5. Guardar la respuesta del asistente
        await self.msg_repo.append_message(
            session_id, "assistant", assistant_text or ""
        )
        self.log.info({"event": "wa.reply", "wa_id": wa_id, "body": assistant_text})

        # 6. Formatear y devolver la respuesta para el webhook
        reply_payload = {
            "messaging_product": "whatsapp",
            "to": wa_id,
            "type": "text",
            "text": {"body": assistant_text},
        }
        return {"ok": True, "reply": reply_payload, "debug": debug_info}
