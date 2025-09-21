import logging
import re
import base64
from typing import Any, Dict, List, Optional

import httpx
from pydantic import ValidationError

from app.config import settings
from app.external.whatsapp_client import WhatsAppClient
from app.llm.ollama_client import OllamaClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage, WhatsAppWebhook
from ..repositories.message_repo import MessageRepository
from ..agent.executor import ToolExecutor
from ..utils.prompt_loader import get_system_prompt
from ..decorators import idempotency_check


class WhatsAppService:
    MAX_TURNS = 3

    def __init__(
        self,
        msg_repo: MessageRepository,
        idempotency_repo: IdempotencyRepository,
        llm_client: OllamaClient,
        tool_executor: ToolExecutor,
        tool_specs: List[Dict[str, Any]],
        whatsapp_client: WhatsAppClient,
    ):
        self.msg_repo = msg_repo
        self.idempotency_repo = idempotency_repo
        self.llm = llm_client
        self.executor = tool_executor
        self.tool_specs = tool_specs
        self.whatsapp_client = whatsapp_client
        self.log = logging.getLogger("app.services.whatsapp")
        self.trace_log = logging.getLogger("app.agent.trace")

    async def _download_and_encode_image(self, media_id: str) -> Optional[str]:
        media_info = await self.whatsapp_client.get_media_url(media_id)
        if not media_info or "url" not in media_info:
            self.log.error(f"Failed to get media URL for ID: {media_id}")
            return None

        image_url = media_info["url"]
        headers = {"Authorization": f"Bearer {settings.whatsapp_access_token}"}

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(image_url, headers=headers)
                response.raise_for_status()
                image_bytes = response.content

            content_type = response.headers.get("content-type", "").lower()
            if not content_type.startswith("image/"):
                self.log.warning(f"Downloaded content is not an image: {content_type}")
                return None

            return base64.b64encode(image_bytes).decode("utf-8")
        except httpx.HTTPStatusError as e:
            self.log.error(f"HTTP error downloading image: {e}", exc_info=True)
            return None
        except Exception as e:
            self.log.error(
                f"Failed to process image from URL {image_url}: {e}", exc_info=True
            )
            return None

    def _clean_response(self, text: str) -> str:
        cleaned_text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
        return cleaned_text.strip()

    async def process_webhook_payload(self, payload: Dict[str, Any]):
        self.log.info(
            {
                "event": "webhook.background_processing.start",
                "payload_snippet": str(payload)[:200],
            }
        )
        try:
            data = WhatsAppWebhook.model_validate(payload)
            change = data.entry[0].changes[0]

            if not change.value.messages:
                self.log.info(
                    "Payload ignorado: No es un mensaje de usuario (probablemente un estado)."
                )
                return

            first_msg: WhatsAppMessage = change.value.messages[0]

            if first_msg.type not in ["text", "image"]:
                self.log.info(f"Mensaje de tipo '{first_msg.type}' ignorado.")
                await self.whatsapp_client.send_text_message(
                    to_phone_number=first_msg.from_number,
                    text="Lo siento, solo puedo procesar mensajes de texto e imágenes.",
                )
                return

            await self.handle_incoming_message(first_msg)

        except ValidationError as e:
            self.log.warning(f"Payload de WhatsApp inválido: {e}")
        except Exception as e:
            self.log.error(
                f"Error procesando el payload en segundo plano: {e}", exc_info=True
            )

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage):
        session_id = message.from_number
        user_content = ""

        if message.type == "text" and message.text:
            user_content = message.text.body
        elif message.type == "image" and message.image:
            user_content = message.image.caption or ""
        # --------------------------------------------------------

        if message.type == "image" and message.image:
            self.log.info(f"Processing image message from {session_id}")
            await self.whatsapp_client.send_text_message(
                to_phone_number=session_id,
                text="Analizando imagen, un momento por favor... 🔬",
            )
            image_b64 = await self._download_and_encode_image(message.image.id)
            if image_b64:
                image_analysis_result = await self.llm.analyze_image(
                    image_b64, user_content
                )
                user_content = image_analysis_result
            else:
                user_content = "Error: No se pudo procesar la imagen enviada."

        if not user_content.strip():
            self.log.warning("User content is empty after processing, skipping agent.")
            return

        self.log.info(
            {"event": "wa.incoming", "from": session_id, "content": user_content}
        )
        await self.msg_repo.append_message(session_id, "user", user_content)

        history_docs = await self.msg_repo.get_thread(session_id, limit=20)
        messages = [{"role": "system", "content": get_system_prompt()}]
        for doc in history_docs:
            if doc["role"] in ["user", "assistant", "tool"]:
                messages.append(
                    {
                        k: v
                        for k, v in doc.items()
                        if k in ["role", "content", "tool_calls"]
                    }
                )

        final_message = "No pude procesar tu solicitud. Un ejecutivo te contactará."
        for turn in range(self.MAX_TURNS):
            self.trace_log.info(
                f"--- AGENT TURN {turn + 1} --- | History Size: {len(messages)} messages"
            )
            response_content, tool_calls = await self.llm.chat_and_plan(
                messages, self.tool_specs
            )

            assistant_message = {"role": "assistant", "content": response_content}
            if tool_calls:
                assistant_message["tool_calls"] = tool_calls
            messages.append(assistant_message)

            if not tool_calls:
                final_message = response_content
                break

            tool_results = await self.executor.execute_calls(tool_calls, session_id)

            for result in tool_results:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": result["id"],
                        "name": result["name"],
                        "content": result["content"],
                    }
                )
        else:
            final_message = "He realizado varios pasos sin llegar a una conclusión."
            self.trace_log.warning("Agent finished due to max turns.")

        cleaned_final_message = self._clean_response(final_message)
        if not cleaned_final_message:
            self.log.warning(
                "La respuesta final del LLM quedó vacía. Enviando mensaje de fallback."
            )
            cleaned_final_message = (
                "No estoy seguro de cómo responder. Un agente te contactará."
            )

        await self.msg_repo.append_message(
            session_id, "assistant", cleaned_final_message
        )
        await self.whatsapp_client.send_text_message(
            to_phone_number=session_id, text=cleaned_final_message
        )
