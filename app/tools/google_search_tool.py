import logging
from typing import Any, Dict, List, Optional
import httpx

from app.tools.base import ToolInterface


GOOGLE_SEARCH_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "search_google_for_oem",
        "description": "Decodifica un Número de Chasis (VIN) para obtener datos del vehículo y buscar la pieza solicitada. Úsalo EXCLUSIVAMENTE cuando el mensaje del cliente contenga un VIN de 17 caracteres.",
        "parameters": {
            "type": "object",
            "properties": {
                "vin": {
                    "type": "string",
                    "description": "El Número de Identificación Vehicular (VIN) de 17 caracteres.",
                },
                "part_description": {
                    "type": "string",
                    "description": "La descripción de la pieza que busca el cliente (ej: 'bomba de agua', 'filtro de aire').",
                },
            },
            "required": ["vin", "part_description"],
        },
    },
}


class GoogleSearchTool(ToolInterface):

    def __init__(self, api_key: str, search_engine_id: str):
        self.api_key = api_key
        self.search_engine_id = search_engine_id
        self.base_url = "https://www.googleapis.com/customsearch/v1"
        self.log = logging.getLogger("app.tools.google")

    def get_specs(self) -> List[Dict[str, Any]]:
        """Devuelve las especificaciones para las dos funciones de esta herramienta."""
        return [GOOGLE_SEARCH_TOOL_SPEC]

    async def search(
        self, vin: str, part_description: str, num_results: int = 5
    ) -> List[Dict[str, str]]:
        """Realiza la búsqueda y devuelve una lista simplificada de resultados."""
        if not all(
            [
                vin,
                vin.strip(),
                len(vin) == 17,
                part_description,
                part_description.strip(),
            ]
        ):
            msg = f"Se intentó buscar con VIN ('{vin}') o descripción de pieza ('{part_description}') inválidos."
            self.log.warning(msg)
            return [{"error": msg}]

        if not self.api_key or not self.search_engine_id:
            self.log.warning("Google Search API Key o CX no configurados.")
            return [{"error": "Google Search no está configurado."}]

        query = f"datos y OEM para {part_description} del vehículo con VIN {vin}"

        self.log.info({"event": "google_search.query", "query": query})

        params = {
            "key": self.api_key,
            "cx": self.search_engine_id,
            "q": query,
            "num": num_results,
        }

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(self.base_url, params=params)
                response.raise_for_status()
            data = response.json()
            results = data.get("items", [])
            simplified_results = [
                {
                    "title": item.get("title"),
                    "link": item.get("link"),
                    "snippet": item.get("snippet"),
                }
                for item in results
            ]

            # --- LOG MEJORADO: Muestra los resultados completos ---
            self.log.info(
                {
                    "event": "google_search.results",
                    "count": len(simplified_results),
                    "results_data": simplified_results,
                }
            )

            return simplified_results
        except httpx.HTTPStatusError as e:
            self.log.error(f"Error API Google Search: {e.response.text}")
            return [
                {"error": f"Error en la API de Google Search: {e.response.status_code}"}
            ]
        except Exception as e:
            self.log.error(f"Error inesperado en Google Search: {e}", exc_info=True)
            return [{"error": "Error inesperado durante la búsqueda en Google."}]

    async def dispatch(
        self, tool_name: str, arguments: Dict[str, Any], session_id: str
    ) -> Any:
        if tool_name == "search_google_for_oem":
            return await self.search(**arguments)
        raise ValueError(f"Herramienta no encontrada en GoogleSearchTool: {tool_name}")
