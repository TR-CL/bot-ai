import logging
from typing import Any, Dict

from app.decorators.idempotency import idempotency_check
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage
from ..repositories.message_repo import MessageRepository
from ..agent.state import AgentState
from ..agent.orchestrator import AgentOrchestrator


class WhatsAppService:
    """
    Orquesta el flujo de mensajes. Ahora su rol es mucho más simple:
    1. Preparar el estado inicial del agente.
    2. Invocar al orquestador.
    3. Guardar y enviar la respuesta final.
    """

    HISTORY_LIMIT: int = 20

    def __init__(
        self,
        msg_repo: MessageRepository,
        idempotency_repo: IdempotencyRepository,
        orchestrator: AgentOrchestrator,
    ):
        self.msg_repo = msg_repo
        self.idempotency_repo = idempotency_repo
        self.orchestrator = orchestrator
        self.log = logging.getLogger("app.services.whatsapp")

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage) -> Dict[str, Any]:
        """
        Punto de entrada principal para procesar un nuevo mensaje de WhatsApp.
        """
        wa_id = message.from_number
        body = message.text.body.strip()
        session_id = wa_id

        self.log.info({"event": "wa.incoming", "wa_id": wa_id, "body": body})

        # 1. Guardar mensaje entrante y cargar historial
        await self.msg_repo.append_message(
            session_id, "user", body, raw=message.model_dump()
        )
        history_docs = await self.msg_repo.get_thread(
            session_id, limit=self.HISTORY_LIMIT
        )

        # 2. Crear el estado inicial para el agente
        initial_state = AgentState(user_query=body, history=history_docs)

        # 3. Invocar al orquestador para que ejecute el bucle de razonamiento
        final_message = await self.orchestrator.run(initial_state)

        # 4. Guardar la respuesta final del agente y enviarla
        await self.msg_repo.append_message(session_id, "assistant", final_message)
        self.log.info({"event": "wa.reply", "wa_id": wa_id, "body": final_message})

        reply_payload = {
            "messaging_product": "whatsapp",
            "to": wa_id,
            "type": "text",
            "text": {"body": final_message},
        }
        # El debug vendrá de los logs del agente, ya no se devuelve aquí.
        return {"ok": True, "reply": reply_payload}
