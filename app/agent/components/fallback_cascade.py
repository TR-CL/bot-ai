import logging
from typing import List, Dict, Any

from app.llm.ollama_client import OllamaClient


class FallbackCascade:
    """
    Proporciona una serie de estrategias de recuperación cuando el LLM no
    logra generar una respuesta final coherente.
    """

    def __init__(self, llm_client: OllamaClient):
        self.llm = llm_client
        self.log = logging.getLogger("app.agent.fallback_cascade")

    async def execute(self, messages: List[Dict[str, Any]]) -> str:
        """
        Ejecuta la cascada de fallbacks en orden.

        Args:
            messages: El historial de la conversación que llevó a la respuesta vacía.

        Returns:
            Una respuesta de texto para enviar al usuario.
        """
        self.log.warning("Iniciando cascada de fallback por respuesta vacía del LLM.")

        # Nivel 1: Reintento Rápido y Simple
        self.log.info("Fallback Nivel 1: Reintento rápido.")
        retry_prompt = "Por favor, responde a la última consulta del usuario de forma breve y amigable, basándote en el contexto."
        messages_for_retry = messages + [{"role": "user", "content": retry_prompt}]

        simple_response, _ = await self.llm.chat_and_plan(messages_for_retry, tools=[])

        if simple_response and simple_response.strip():
            self.log.info("Fallback Nivel 1 tuvo éxito.")
            return simple_response

        self.log.warning(
            "Fallback Nivel 1 falló. Pasando al Nivel 3 (Mensaje Genérico)."
        )

        self.log.error(
            "Todos los niveles de fallback fallaron. Devolviendo mensaje genérico."
        )
        generic_message = "Estoy teniendo dificultades para procesar tu solicitud. Un agente humano se pondrá en contacto contigo en breve."
        return generic_message
