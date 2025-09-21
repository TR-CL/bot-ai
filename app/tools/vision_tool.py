import logging
import base64
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings
from app.external.whatsapp_client import WhatsAppClient
from app.llm.ollama_client import OllamaClient
from app.tools.base import ToolInterface

VISION_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "analyze_part_image",
        "description": "Analiza la imagen de un repuesto de auto para identificar la pieza, su marca y cualquier número de parte visible. Úsalo cuando el usuario envíe una imagen.",
        "parameters": {
            "type": "object",
            "properties": {
                "media_id": {
                    "type": "string",
                    "description": "El ID del medio (imagen) proporcionado en el mensaje del usuario.",
                },
                "user_caption": {
                    "type": "string",
                    "description": "El texto o caption que el usuario escribió junto con la imagen.",
                },
            },
            "required": ["media_id", "user_caption"],
        },
    },
}


class VisionTool(ToolInterface):
    def __init__(self, whatsapp_client: WhatsAppClient, llm_client: OllamaClient):
        self.whatsapp_client = whatsapp_client
        self.llm_client = llm_client
        self.log = logging.getLogger("app.tools.vision")

    def get_specs(self) -> List[Dict[str, Any]]:
        return [VISION_TOOL_SPEC]

    async def _download_and_encode_image(self, media_id: str) -> Optional[str]:
        """Orquesta la obtención de la URL, la descarga y la codificación a Base64."""
        self.log.info(f"Iniciando descarga de imagen para media_id: {media_id}")

        media_info = await self.whatsapp_client.get_media_url(media_id)
        if not media_info or "url" not in media_info:
            self.log.error(f"Fallo al obtener la URL del medio para el ID: {media_id}")
            return None

        image_url = media_info["url"]
        self.log.info(f"URL de imagen obtenida: {image_url}")

        headers = {"Authorization": f"Bearer {settings.whatsapp_access_token}"}

        try:
            async with httpx.AsyncClient() as client:
                self.log.info(f"Descargando imagen desde {image_url[:100]}...")
                response = await client.get(image_url, headers=headers)
                response.raise_for_status()
                image_bytes = response.content

            self.log.info(
                f"Imagen descargada exitosamente ({len(image_bytes)} bytes). Codificando a Base64..."
            )
            encoded_image = base64.b64encode(image_bytes).decode("utf-8")
            self.log.info("Codificación a Base64 completada.")
            return encoded_image

        except httpx.HTTPStatusError as e:
            self.log.error(
                f"Error de estado HTTP al descargar la imagen: {e.response.status_code} - {e.response.text}",
                exc_info=True,
            )
            return "Error al descargar la imagen: Código de estado inválido."
        except Exception as e:
            self.log.error(
                f"Fallo al procesar la imagen desde la URL {image_url}: {e}",
                exc_info=True,
            )
            return "Error al descargar o procesar la imagen."

    async def dispatch(
        self, tool_name: str, arguments: Dict[str, Any], session_id: str
    ) -> str:
        self.log.info(f"Dispatching VisionTool con argumentos: {arguments}")
        if tool_name != "analyze_part_image":
            self.log.error(
                f"Intento de llamar a una herramienta desconocida: {tool_name}"
            )
            raise ValueError(f"Herramienta desconocida en VisionTool: {tool_name}")

        media_id = arguments.get("media_id")
        user_caption = arguments.get("user_caption", "")

        if not media_id:
            self.log.warning("Llamada a VisionTool sin media_id.")
            return "Error: No se proporcionó un media_id para analizar."

        image_b64 = await self._download_and_encode_image(media_id)
        if not image_b64 or "Error" in image_b64:
            self.log.error(
                f"Fallo en _download_and_encode_image. Resultado: {image_b64}"
            )

            return (
                image_b64
                if image_b64 is not None
                else "Error: No se pudo descargar o procesar la imagen."
            )

        self.log.info("Llamando al modelo de visión para analizar la imagen...")
        analysis_result = await self.llm_client.analyze_image(image_b64, user_caption)
        self.log.info(
            f"Análisis de visión completado. Resultado: {analysis_result[:200]}..."
        )
        return analysis_result
