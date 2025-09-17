import logging
from typing import Any, Dict, List, Optional

import httpx
from ..config import settings

# La especificación ahora está lógicamente junto a su clase.
_GOOGLE_SEARCH_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "search_google_for_oem",
        "description": "Decodifica un Número de Chasis (VIN) proporcionado por el cliente para obtener datos del vehículo. Úsalo EXCLUSIVAMENTE cuando el mensaje del cliente contenga un VIN de 17 caracteres.",
        "parameters": {
            "type": "object",
            "properties": {
                "vin": {
                    "type": "string",
                    "description": "El Número de Identificación Vehicular (VIN) de 17 caracteres extraído del mensaje del cliente.",
                },
            },
            "required": ["vin"],
        },
    },
}


class GoogleSearchTool:
    def __init__(self, api_key: str, search_engine_id: str):
        self.api_key = api_key
        self.search_engine_id = search_engine_id
        self.base_url = "https://www.googleapis.com/customsearch/v1"
        self.log = logging.getLogger("app.tools.google")

    def get_spec(self) -> Dict[str, Any]:
        """Devuelve la especificación de la herramienta para el LLM."""
        return _GOOGLE_SEARCH_TOOL_SPEC

    async def search(self, vin: str, num_results: int = 5) -> List[Dict[str, str]]:
        """Realiza la búsqueda y devuelve una lista simplificada de resultados."""
        if not vin or not vin.strip() or len(vin) != 17:
            self.log.warning(f"Se intentó buscar con un VIN inválido: '{vin}'.")
            return [{"error": "El VIN proporcionado es inválido."}]

        if not self.api_key or not self.search_engine_id:
            self.log.warning("Google Search API Key o CX no configurados.")
            return [{"error": "Google Search no está configurado."}]

        query = f"datos del vehículo para el VIN {vin}"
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
            self.log.info(
                f"Google search for '{query}' devolvió {len(simplified_results)} resultados."
            )
            return simplified_results
        except httpx.HTTPStatusError as e:
            self.log.error(f"Error API Google Search: {e.response.text}")
            return [
                {"error": f"Error en la API de Google Search: {e.response.status_code}"}
            ]
        except Exception as e:
            self.log.error(f"Error inesperado en Google Search: {e}")
            return [{"error": "Error inesperado durante la búsqueda en Google."}]

    async def dispatch(self, name: str, arguments: Dict[str, Any]):
        if name == "search_google_for_oem":
            return await self.search(**arguments)
        raise ValueError(f"Herramienta no encontrada en GoogleSearchTool: {name}")
