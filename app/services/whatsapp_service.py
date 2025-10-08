import logging
import re
from typing import Any, Dict

from pydantic import ValidationError

from app.agent.components.fallback_cascade import FallbackCascade
from app.agent.components.planner import Planner
from app.agent.components.responder import Responder
from app.agent.components.tool_runner import ToolRunner
from app.decorators import idempotency_check
from app.external.whatsapp_client import WhatsAppClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.message_repo import MessageRepository
from app.schemas.whatsapp import WhatsAppMessage, WhatsAppWebhook


class WhatsAppService:
    """
    Orquesta el flujo de conversación utilizando el patrón Planner-Executor-Responder.
    Este servicio ya no contiene la lógica del agente, sino que delega
    la responsabilidad a los componentes especializados.
    """

    def __init__(
        self,
        msg_repo: MessageRepository,
        idempotency_repo: IdempotencyRepository,
        whatsapp_client: WhatsAppClient,
        planner: Planner,
        tool_runner: ToolRunner,
        responder: Responder,
        fallback_cascade: FallbackCascade,
    ):
        self.msg_repo = msg_repo
        self.idempotency_repo = idempotency_repo
        self.whatsapp_client = whatsapp_client
        self.planner = planner
        self.tool_runner = tool_runner
        self.responder = responder
        self.fallback_cascade = fallback_cascade
        self.log = logging.getLogger("app.services.whatsapp")

    def _clean_response(self, text: str) -> str:
        """Limpia el texto de salida de posibles artefactos del LLM."""
        # Elimina posibles etiquetas <think> que el modelo pueda generar.
        cleaned_text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
        return cleaned_text.strip()

    async def process_webhook_payload(self, payload: Dict[str, Any]):
        """Valida y extrae el mensaje del payload del webhook."""
        try:
            # Validamos que sea un mensaje de usuario para evitar procesar notificaciones de estado.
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
            self.log.error(f"Error fatal procesando payload: {e}", exc_info=True)

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage):
        """
        Gestiona un mensaje entrante siguiendo el nuevo flujo orquestado.
        Ya no usa un bucle, sino una secuencia clara de llamadas a los componentes.
        """
        session_id = message.from_number
        user_content = ""

        # 1. Normalizar la entrada del usuario
        if message.type == "text" and message.text:
            user_content = message.text.body
        elif message.type == "image" and message.image:
            # Preparamos un texto que instruye al LLM a usar la herramienta de visión
            caption = message.image.caption or "sin texto"
            media_id = message.image.id
            user_content = (
                f"El cliente ha enviado una imagen (media_id: '{media_id}').\n"
                f"El texto que la acompaña es: '{caption}'.\n"
                "Debes usar la herramienta 'analyze_part_image' para entender la imagen."
            )

        if not user_content.strip():
            self.log.warning("Contenido de usuario vacío, ignorando mensaje.")
            return

        self.log.info(f"Nuevo mensaje de {session_id}: '{user_content[:100]}...'")
        await self.msg_repo.append_message(
            session_id, "user", user_content, raw_msg=message.model_dump()
        )

        messages = await self.msg_repo.get_formatted_thread(session_id)
        final_message = ""

        # 2. Planificación (Planner)
        plan = await self.planner.create_plan(messages)

        # 3. Decisión de Flujo: Ejecutar herramientas o responder directamente
        if not plan.tool_calls:
            self.log.info(
                "El plan no requiere herramientas. Generando respuesta directa."
            )
            final_message = await self.responder.generate_response(messages)
        else:
            self.log.info(
                f"El plan contiene {len(plan.tool_calls)} herramienta(s). Ejecutando..."
            )
            # Guardamos el razonamiento del LLM para tener un historial completo
            await self.msg_repo.append_message(session_id, "assistant", plan.reasoning)

            # 4. Ejecución (ToolRunner)
            execution_report = await self.tool_runner.execute_plan(plan, session_id)

            # Actualizamos el historial para la etapa final de síntesis
            messages_with_plan = await self.msg_repo.get_formatted_thread(session_id)

            # 5. Síntesis de Respuesta (Responder)
            final_message = await self.responder.generate_response(
                messages_with_plan, execution_report
            )

        # 6. Cascada de Fallback (si la síntesis falla)
        if not final_message.strip():
            self.log.warning(
                "La respuesta del Responder está vacía. Activando FallbackCascade."
            )
            # Pasamos el historial original que causó el problema
            final_message = await self.fallback_cascade.execute(messages)

        # 7. Envío final al usuario
        cleaned_final_message = self._clean_response(final_message)
        await self.msg_repo.append_message(
            session_id, "assistant", cleaned_final_message, is_final_response=True
        )
        await self.whatsapp_client.send_text_message(
            to_phone_number=session_id, text=cleaned_final_message
        )
        self.log.info(
            f"Respuesta enviada a {session_id}: '{cleaned_final_message[:100]}...'"
        )
