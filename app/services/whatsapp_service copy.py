import logging
import re
from typing import Any, Dict, List

from pydantic import ValidationError

from app.llm.ollama_client import OllamaClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage, WhatsAppWebhook
from ..repositories.message_repo import MessageRepository
from ..agent.executor import ToolExecutor
from ..utils.prompt_loader import get_system_prompt
from ..decorators import idempotency_check
from ..external.whatsapp_client import WhatsAppClient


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

    def _clean_response(self, text: str) -> str:
        cleaned_text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
        return cleaned_text.strip()

    async def process_webhook_payload(self, payload: Dict[str, Any]):
        try:
            value = (
                payload.get("entry", [{}])[0].get("changes", [{}])[0].get("value", {})
            )
            if "messages" not in value:
                self.log.info("Payload ignorado: No es un mensaje de usuario.")
                return

            data = WhatsAppWebhook.model_validate(payload)
            msg = data.entry[0].changes[0].value.messages[0]

            if msg.type not in ["text", "image"]:
                await self.whatsapp_client.send_text_message(
                    to_phone_number=msg.from_number,
                    text="Lo siento, solo puedo procesar mensajes de texto e imágenes.",
                )
                return

            await self.handle_incoming_message(msg)
        except ValidationError as e:
            self.log.warning(f"Payload de WhatsApp inválido: {e}")
        except Exception as e:
            self.log.error(f"Error procesando payload: {e}", exc_info=True)

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage):
        session_id = message.from_number
        user_content = ""

        if message.type == "text" and message.text:
            user_content = message.text.body
        elif message.type == "image" and message.image:
            caption = message.image.caption or "sin texto"
            media_id = message.image.id
            user_content = (
                f"El cliente ha enviado una imagen (media_id: '{media_id}').\n"
                f"El texto que la acompaña es: '{caption}'.\n"
                "Debes usar la herramienta 'analyze_part_image' para entender la imagen."
            )

        if not user_content.strip():
            self.log.warning("Contenido de usuario vacío, saltando agente.")
            return

        self.log.info(
            {"event": "wa.incoming", "from": session_id, "content": user_content}
        )
        await self.msg_repo.append_message(session_id, "user", user_content)

        history_docs = await self.msg_repo.get_thread(session_id, limit=20)

        # Siempre empezamos con el system prompt.
        messages = [{"role": "system", "content": get_system_prompt()}]

        # Reconstruimos el historial a partir de la BD, pero solo con mensajes de usuario y asistente.
        messages.extend(
            {"role": doc["role"], "content": doc["content"]}
            for doc in history_docs
            if doc["role"] in ["user", "assistant"]
        )

        final_message = "No pude procesar tu solicitud. Un ejecutivo te contactará."
        for turn in range(self.MAX_TURNS):
            self.trace_log.info(
                f"--- AGENT TURN {turn + 1} --- | History Size: {len(messages)} messages"
            )
            response_content, tool_calls = await self.llm.chat_and_plan(
                messages, self.tool_specs
            )

            if not tool_calls:
                self.trace_log.info("Plan: No tool calls. Responding to user.")
                final_message = response_content
                break

            self.trace_log.info(
                f"Plan: Execute tools -> {[tc['function']['name'] for tc in tool_calls]}"
            )

            tool_results = await self.executor.execute_calls(tool_calls, session_id)

            # --- ¡CAMBIO CLAVE! SIMPLIFICACIÓN DEL HISTORIAL ---
            # En lugar de añadir los complejos objetos 'tool' y 'assistant' con 'tool_calls',
            # añadimos un único mensaje de 'assistant' que resume la acción y el resultado.
            # Esto es mucho más fácil de interpretar para los LLMs locales.

            summary_of_actions = (
                f"Realicé las siguientes búsquedas y obtuve estos resultados:\n"
            )
            for res in tool_results:
                summary_of_actions += (
                    f"- Herramienta '{res['name']}': {res['content']}\n"
                )

            # Añadimos este resumen al historial como si fuera el pensamiento del asistente.
            messages.append({"role": "assistant", "content": summary_of_actions})

        else:
            final_message = "He realizado varios pasos sin llegar a una conclusión."

        cleaned_final_message = self._clean_response(final_message)
        if not cleaned_final_message:
            cleaned_final_message = (
                "No estoy seguro de cómo responder. Un agente te contactará."
            )

        # Guardamos solo la respuesta final y limpia.
        await self.msg_repo.append_message(
            session_id, "assistant", cleaned_final_message
        )
        await self.whatsapp_client.send_text_message(
            to_phone_number=session_id, text=cleaned_final_message
        )
