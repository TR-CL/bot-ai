from abc import ABC, abstractmethod
from typing import Any, Dict, List, Tuple


class LLMClient(ABC):
    """
    Define la interfaz que todos los clientes de LLM deben implementar.
    """

    @abstractmethod
    async def chat_with_tools(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]], tool_executor
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Debe ejecutar el ciclo completo de chat con herramientas y devolver
        la respuesta final del asistente y los pasos de depuración.
        """
        pass
