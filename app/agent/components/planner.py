import logging
import json
from typing import List, Dict, Any

from pydantic import ValidationError

from app.llm.ollama_client import OllamaClient
from app.schemas.agent import Plan, ToolCall


class Planner:
    """
    Componente responsable de analizar el historial de la conversación y
    crear un plan de ejecución estructurado.
    """

    def __init__(self, llm_client: OllamaClient, tool_specs: List[Dict[str, Any]]):
        """
        Inicializa el Planner.

        Args:
            llm_client: Cliente para comunicarse con el modelo de lenguaje.
            tool_specs: La lista de especificaciones de herramientas disponibles.
        """
        self.llm = llm_client
        self.tool_specs = tool_specs
        self.log = logging.getLogger("app.agent.planner")

    async def create_plan(self, messages: List[Dict[str, Any]]) -> Plan:
        """
        Genera un plan de acción llamando al LLM.

        Encapsula la lógica para manejar tanto el modo 'native' como 'fallback'
        del cliente LLM y transforma la salida del modelo en un objeto `Plan` robusto.

        Args:
            messages: El historial de mensajes de la conversación actual.

        Returns:
            Un objeto Plan que contiene el razonamiento y las llamadas a herramientas.
        """
        self.log.info(f"Creando plan con {len(messages)} mensajes en historial.")

        reasoning, raw_tool_calls = await self.llm.chat_and_plan(
            messages, self.tool_specs
        )

        if not raw_tool_calls:
            self.log.info(
                "El plan no contiene llamadas a herramientas. Solo razonamiento."
            )
            return Plan(reasoning=reasoning, tool_calls=[])

        self.log.info(
            f"Plan preliminar contiene {len(raw_tool_calls)} llamadas a herramientas."
        )

        parsed_tool_calls: List[ToolCall] = []
        for call_data in raw_tool_calls:
            try:
                func_details = call_data.get("function", {})

                arguments = func_details.get("arguments", {})
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        self.log.warning(
                            f"Argumentos en formato string JSON inválido: {arguments}. Saltando herramienta."
                        )
                        continue

                tool_call = ToolCall(
                    name=func_details.get("name"),
                    arguments=arguments,
                )
                parsed_tool_calls.append(tool_call)

            except ValidationError as e:
                self.log.warning(
                    f"Fallo la validación Pydantic para una tool_call: {call_data}. Error: {e}"
                )
            except Exception as e:
                self.log.error(
                    f"Error inesperado procesando tool_call: {call_data}. Error: {e}",
                    exc_info=True,
                )

        if not parsed_tool_calls:
            self.log.warning(
                "Todas las tool_calls fueron inválidas. El plan se ejecutará sin herramientas."
            )

        return Plan(reasoning=reasoning, tool_calls=parsed_tool_calls)
