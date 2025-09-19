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

    # @abstractmethod
    # async def extract_data_from_text(self, text: str, prompt: str) -> Dict[str, Any]:
    #     """
    #     Debe tomar un texto de usuario y un prompt, y forzar al LLM a devolver
    #     un JSON estructurado con los datos extraídos.
    #     """
    #     pass

    @abstractmethod
    async def generate_json(self, messages: List[Dict[str, Any]]) -> str:
        """
        Debe llamar al LLM con la instrucción de devolver únicamente un JSON válido
        y devolver la cadena de texto JSON resultante.
        """
        pass
