import logging
from typing import Any, Dict, List
import json

from app.llm.ollama_client import OllamaClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage
from ..repositories.message_repo import MessageRepository
from ..agent.executor import ToolExecutor
from ..utils.prompt_loader import get_system_prompt
from ..decorators import idempotency_check


class WhatsAppService:
    """
    Orquesta el flujo de mensajes de principio a fin, conteniendo la lógica del agente.
    Ahora utiliza un enfoque de "Tool-Based Planning" para maximizar la flexibilidad del LLM.
    """

    MAX_TURNS = 3  # Máximo de 3 intercambios herramienta <-> LLM para evitar bucles.

    def __init__(
        self,
        msg_repo: MessageRepository,
        idempotency_repo: IdempotencyRepository,
        llm_client: OllamaClient,
        tool_executor: ToolExecutor,
        tool_specs: List[Dict[str, Any]],
    ):
        self.msg_repo = msg_repo
        self.idempotency_repo = idempotency_repo
        self.llm = llm_client
        self.executor = tool_executor
        self.tool_specs = tool_specs
        self.log = logging.getLogger("app.services.whatsapp")
        self.trace_log = logging.getLogger("app.agent.trace")

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage) -> Dict[str, Any]:
        """
        Punto de entrada que ahora maneja el ciclo completo de "tool calling".
        """
        wa_id = message.from_number
        body = message.text.body.strip()
        session_id = wa_id

        self.log.info({"event": "wa.incoming", "wa_id": wa_id, "body": body})

        # 1. Guardar mensaje entrante
        await self.msg_repo.append_message(session_id, "user", body)

        # 2. Cargar historial y preparar mensajes para el LLM
        history = await self.msg_repo.get_thread(session_id, limit=20)
        messages = [{"role": "system", "content": get_system_prompt()}]
        for doc in history:
            # Reconstruir el historial en el formato que espera la API de Ollama
            if doc["role"] == "user":
                messages.append({"role": "user", "content": doc["content"]})
            elif doc["role"] == "assistant":
                # Si el asistente llamó a herramientas, se reconstruye esa estructura
                raw_msg = doc.get("raw", {})
                if "tool_calls" in raw_msg:
                    messages.append(
                        {"role": "assistant", "tool_calls": raw_msg["tool_calls"]}
                    )
                else:
                    messages.append({"role": "assistant", "content": doc["content"]})
            elif doc["role"] == "tool":
                raw_msg = doc.get("raw", {})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": raw_msg.get("id"),
                        "name": raw_msg.get("name"),
                        "content": doc.get("content"),
                    }
                )

        # --- 3. Bucle principal del Agente ---
        final_message = (
            "No pude procesar tu solicitud en este momento. Un ejecutivo te contactará."
        )

        for turn in range(self.MAX_TURNS):
            self.trace_log.info(
                f"--- AGENT TURN {turn + 1} --- | History Size: {len(messages)} messages"
            )

            response_content, tool_calls = await self.llm.chat_and_plan(
                messages, self.tool_specs
            )

            # Si el LLM no planea usar herramientas, la conversación termina.
            if not tool_calls:
                self.trace_log.info("Plan: No tool calls. Responding to user.")
                final_message = response_content
                break

            # Si el LLM planea herramientas, se ejecutan.
            planned_tools = ", ".join(
                [tc.get("function", {}).get("name", "N/A") for tc in tool_calls]
            )
            self.trace_log.info(f"Plan: Execute tools -> {planned_tools}")

            # Añadir el plan del asistente (los tool_calls) al historial
            messages.append(
                {
                    "role": "assistant",
                    "content": response_content,
                    "tool_calls": tool_calls,
                }
            )
            await self.msg_repo.append_message(
                session_id,
                "assistant",
                response_content,
                raw={"tool_calls": tool_calls},
            )

            # Ejecutar herramientas y obtener resultados
            tool_results = await self.executor.execute_calls(tool_calls)

            # Añadir los resultados de las herramientas al historial para el siguiente turno
            for result in tool_results:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": result["id"],
                        "name": result["name"],
                        "content": result["content"],
                    }
                )
                await self.msg_repo.append_message(
                    session_id, "tool", result["content"], raw=result
                )

        else:  # Se ejecuta si el for termina sin un 'break'
            final_message = "He realizado varios pasos sin llegar a una conclusión. Un ejecutivo te contactará para ayudarte mejor."
            self.trace_log.warning("Agent finished due to max turns.")

        # 4. Guardar respuesta final y construir payload para WhatsApp
        await self.msg_repo.append_message(session_id, "assistant", final_message)
        self.log.info({"event": "wa.reply", "wa_id": wa_id, "body": final_message})

        return {
            "ok": True,
            "reply": {
                "messaging_product": "whatsapp",
                "to": wa_id,
                "type": "text",
                "text": {"body": final_message},
            },
        }
