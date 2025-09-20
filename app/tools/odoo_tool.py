import logging
from typing import Any, Dict

from app.tools.base import ToolInterface
from ..services.odoo_service import OdooService

log = logging.getLogger("app.tools.odoo")

# La especificación ahora está lógicamente junto a su clase.
ODOO_LEAD_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "create_odoo_lead",
        "description": "Úsalo como ÚLTIMO RECURSO cuando no encuentras un repuesto en el inventario ni en Google. Escala la conversación a un operador humano creando un ticket en Odoo.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_query": {
                    "type": "string",
                    "description": "La pregunta o consulta original y completa del cliente.",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "El número de teléfono del cliente (WhatsApp ID) para que el operador pueda contactarlo.",
                },
                "chat_summary": {
                    "type": "string",
                    "description": "Un resumen muy breve de la conversación y lo que ya se ha intentado (ej: 'Se buscó por OEM 12345 sin éxito').",
                },
            },
            "required": ["customer_query", "customer_phone", "chat_summary"],
        },
    },
}


class OdooTool(ToolInterface):
    def __init__(self):
        self.service = OdooService()

    def get_specs(self) -> list[Dict[str, Any]]:
        return [ODOO_LEAD_TOOL_SPEC]

    async def create_lead(
        self, customer_query: str, customer_phone: str, chat_summary: str
    ) -> Dict[str, Any]:
        """Prepara los datos y llama al servicio de Odoo para crear el lead."""
        log.info(f"Iniciando creación de lead para {customer_phone}")
        title = f"Solicitud WhatsApp: {customer_query[:40]}..."
        description = (
            f"Consulta Original del Cliente:\n---\n{customer_query}\n---\n\n"
            f"Resumen de la Interacción del Bot:\n---\n{chat_summary}\n---\n\n"
            f"Contacto: {customer_phone}"
        )
        result = await self.service.create_lead(
            name=title, contact_phone=customer_phone, description=description
        )
        return result

    async def dispatch(self, tool_name: str, arguments: Dict[str, Any]):
        if tool_name == "create_odoo_lead":
            if "customer_phone" not in arguments or not arguments["customer_phone"]:
                log.warning(
                    "customer_phone no fue proporcionado por el LLM en la llamada a Odoo."
                )
                arguments["customer_phone"] = "N/A"
            return await self.create_lead(**arguments)
        raise ValueError(f"Herramienta no encontrada en OdooTool: {tool_name}")
