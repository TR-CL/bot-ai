import logging
import re
from typing import Any, Dict, List

from app.llm.ollama_client import OllamaClient
from app.repositories.idempotency_repo import IdempotencyRepository
from app.schemas.whatsapp import WhatsAppMessage
from app.services.base import BaseService
from ..repositories.message_repo import MessageRepository
from ..agent.executor import ToolExecutor
from ..utils.prompt_loader import get_system_prompt
from ..decorators import idempotency_check


class WhatsAppService(BaseService):
    """
    Orquesta el flujo de mensajes de principio a fin.
    """

    MAX_TURNS = 3

    def __init__(
        self,
        msg_repo: MessageRepository,
        idempotency_repo: IdempotencyRepository,
        llm_client: OllamaClient,
        tool_executor: ToolExecutor,
        tool_specs: List[Dict[str, Any]],
    ):
        super().__init__()
        self.msg_repo = msg_repo
        self.idempotency_repo = idempotency_repo
        self.llm = llm_client
        self.executor = tool_executor
        self.tool_specs = tool_specs
        self.trace_log = logging.getLogger("app.agent.trace")

    def _clean_response(self, text: str) -> str:
        cleaned_text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
        return cleaned_text.strip()

    def _reconstruct_history(
        self, history_docs: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        messages = [{"role": "system", "content": get_system_prompt()}]
        for doc in history_docs:
            if doc["role"] == "user":
                messages.append({"role": "user", "content": doc["content"]})
            elif doc["role"] == "assistant":
                content = doc["content"]
                cleaned_content = re.sub(
                    r"\s*\(ej\..*?\)", "", content, flags=re.IGNORECASE
                )
                messages.append({"role": "assistant", "content": cleaned_content})
        return messages

    @idempotency_check
    async def handle_incoming_message(self, message: WhatsAppMessage) -> Dict[str, Any]:
        session_id = message.from_number
        body = message.text.body.strip()

        self.log.info({"event": "wa.incoming", "wa_id": session_id, "body": body})

        await self.msg_repo.append_message(session_id, "user", body)

        history_docs = await self.msg_repo.get_thread(session_id, limit=20)
        messages = self._reconstruct_history(history_docs)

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

            planned_tools = ", ".join(
                [tc.get("function", {}).get("name", "N/A") for tc in tool_calls]
            )
            self.trace_log.info(f"Plan: Execute tools -> {planned_tools}")

            messages.append(
                {
                    "role": "assistant",
                    "content": response_content,
                    "tool_calls": tool_calls,
                }
            )

            # Pasamos el session_id al ejecutor de herramientas.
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
            final_message = "He realizado varios pasos sin llegar a una conclusión. Un ejecutivo te contactará."
            self.trace_log.warning("Agent finished due to max turns.")

        cleaned_final_message = self._clean_response(final_message)

        await self.msg_repo.append_message(
            session_id, "assistant", cleaned_final_message
        )
        self.log.info(
            {"event": "wa.reply", "wa_id": session_id, "body": cleaned_final_message}
        )

        return {
            "ok": True,
            "reply": {
                "messaging_product": "whatsapp",
                "to": session_id,
                "type": "text",
                "text": {"body": cleaned_final_message},
            },
        }
