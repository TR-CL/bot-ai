import logging
import httpx
from typing import Any, Dict, Optional
from ..config import settings
from ..decorators import retry_on_exception

log = logging.getLogger("app.clients.whatsapp")


class WhatsAppClient:
    """
    Cliente dedicado para interactuar con la API de Meta para WhatsApp.
    """

    def __init__(self):
        # La URL base ahora es para la API de Graph en general
        self.base_api_url = "https://graph.facebook.com/v20.0"
        self.messages_url = (
            f"{self.base_api_url}/{settings.whatsapp_phone_number_id}/messages"
        )
        self.headers = {
            "Authorization": f"Bearer {settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        }
        self.http_client = httpx.AsyncClient(timeout=30.0)

    @retry_on_exception(max_retries=2, delay=1)
    async def get_media_url(self, media_id: str) -> Optional[Dict[str, Any]]:
        """
        NUEVO: Obtiene la información de un medio (imagen) a partir de su ID.
        Devuelve un diccionario con la URL de descarga y otros metadatos.
        """
        if settings.whatsapp_simulation_mode:
            log.warning("get_media_url no funciona en modo simulación.")
            return None

        url = f"{self.base_api_url}/{media_id}"
        try:
            response = await self.http_client.get(
                url, headers={"Authorization": self.headers["Authorization"]}
            )
            response.raise_for_status()
            log.info(f"Media info retrieved for id {media_id}")
            return response.json()
        except httpx.HTTPStatusError as e:
            log.error(
                f"Error getting media URL for {media_id}: {e.response.status_code} - {e.response.text}",
                exc_info=True,
            )
            return None

    @retry_on_exception(max_retries=3, delay=2)
    async def send_text_message(self, to_phone_number: str, text: str):
        """
        Envía un mensaje de texto simple a un número de teléfono.
        """
        if settings.whatsapp_simulation_mode:
            log.info(
                {
                    "event": "whatsapp_client.simulation",
                    "to": to_phone_number,
                    "body": text,
                }
            )
            return

        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone_number,
            "type": "text",
            "text": {"body": text},
        }

        try:
            response = await self.http_client.post(
                self.messages_url, headers=self.headers, json=payload
            )
            response.raise_for_status()
            log.info(
                {
                    "event": "whatsapp_client.send.success",
                    "to": to_phone_number,
                    "response_code": response.status_code,
                }
            )
        except httpx.HTTPStatusError as e:
            log.error(
                {
                    "event": "whatsapp_client.send.error",
                    "to": to_phone_number,
                    "error_code": e.response.status_code,
                    "error_body": e.response.text,
                },
                exc_info=True,
            )
            raise
