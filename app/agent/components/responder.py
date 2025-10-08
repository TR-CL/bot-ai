import logging
from typing import List, Dict, Any, Optional

from app.llm.ollama_client import OllamaClient
from app.schemas.agent import ExecutionReport


class Responder:
    """
    Componente final del ciclo del agente. Su tarea es sintetizar los
    resultados de las herramientas y el historial de la conversación en
    una respuesta final y amigable para el usuario.
    """

    def __init__(self, llm_client: OllamaClient):
        self.llm = llm_client
        self.log = logging.getLogger("app.agent.responder")

    def _format_tool_results_for_prompt(self, report: ExecutionReport) -> str:
        """
        Convierte el ExecutionReport en un string legible por el LLM
        para añadirlo al historial.
        """
        if not report.results:
            return ""

        formatted_results = []
        for result in report.results:
            if result.success:
                content = result.output
            else:
                content = f"Error al ejecutar la herramienta: {result.error}"

            # Formato que simula una observación de los resultados de las herramientas.
            formatted_results.append(
                f"Observación de la herramienta '{result.tool_name}':\n"
                f"```json\n{content}\n```"
            )

        return "\n\n".join(formatted_results)

    async def generate_response(
        self,
        messages: List[Dict[str, Any]],
        execution_report: Optional[ExecutionReport] = None,
    ) -> str:
        """
        Genera la respuesta final para el usuario.

        Args:
            messages: El historial de la conversación hasta el momento.
            execution_report: (Opcional) El informe con los resultados de las herramientas.

        Returns:
            La cadena de texto con la respuesta final para el usuario, o una cadena vacía si falla.
        """
        if execution_report and execution_report.results:
            self.log.info(
                f"Sintetizando respuesta con {len(execution_report.results)} resultados de herramientas."
            )
            tool_results_content = self._format_tool_results_for_prompt(
                execution_report
            )
            messages.append({"role": "user", "content": tool_results_content})
        else:
            self.log.info("Generando respuesta directa sin resultados de herramientas.")

        # Hacemos una última llamada al LLM, pero esta vez sin herramientas (tools=[])
        # para forzar una respuesta conversacional.
        final_response, _ = await self.llm.chat_and_plan(messages, tools=[])

        if not final_response or not final_response.strip():
            self.log.warning(
                "El LLM devolvió una respuesta vacía en la etapa de síntesis."
            )
            return ""  # Devolvemos vacío para que el orquestador sepa que debe usar el fallback.

        return final_response
