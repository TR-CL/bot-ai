import logging
from typing import Any, Dict

from app.tools.base import ToolInterface
from ..services.odoo_service import OdooService

log = logging.getLogger("app.tools.odoo")

ASSISTANCE_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "request_human_assistance",
        "description": "Úsalo como ÚLTIMO RECURSO si no encuentras un repuesto tras haber intentado al menos una búsqueda. Escala la conversación a un vendedor humano.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_query": {
                    "type": "string",
                    "description": "La pregunta o consulta original y completa del cliente.",
                },
                "chat_summary": {
                    "type": "string",
                    "description": "Un resumen muy breve de la conversación y lo que ya se ha intentado (ej: 'Se buscó por OEM 12345 sin éxito').",
                },
            },
            "required": ["customer_query", "chat_summary"],
        },
    },
}

QUOTATION_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "create_draft_quotation",
        "description": "Úsalo DESPUÉS de una búsqueda exitosa, cuando el cliente confirma qué repuesto(s) le interesan para generar una cotización.",
        "parameters": {
            "type": "object",
            "properties": {
                "products": {
                    "type": "array",
                    "description": "Una lista de los productos a cotizar. Debes incluir 'product_id' y 'description' de los resultados de búsqueda.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "product_id": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": ["product_id", "description"],
                    },
                }
            },
            "required": ["products"],
        },
    },
}


class OdooTool(ToolInterface):
    def __init__(self):
        self.service = OdooService()

    def get_specs(self) -> list[Dict[str, Any]]:
        return [ASSISTANCE_TOOL_SPEC, QUOTATION_TOOL_SPEC]

    async def dispatch(
        self, tool_name: str, arguments: Dict[str, Any], session_id: str
    ) -> Dict[str, Any]:
        """
        Punto de entrada único que ahora recibe el session_id para
        inyectarlo automáticamente en las llamadas que lo necesiten.
        """
        log.info(f"Dispatching OdooTool call: {tool_name}")

        if tool_name == "request_human_assistance":
            arguments["customer_phone"] = session_id
            return await self.service.create_opportunity_for_assistance(**arguments)

        if tool_name == "create_draft_quotation":
            arguments["customer_phone"] = session_id
            return await self.service.create_quotation(**arguments)

        raise ValueError(f"Herramienta no encontrada en OdooTool: {tool_name}")
