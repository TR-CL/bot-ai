from abc import ABC, abstractmethod
from typing import Any, Dict, List


class ToolInterface(ABC):
    """
    Define una interfaz estandarizada para todas las herramientas.
    Esto asegura que cada herramienta exponga su especificación (schema)
    y una forma única de ser ejecutada (dispatch).
    """

    @abstractmethod
    def get_specs(self) -> List[Dict[str, Any]]:
        """Devuelve la especificación de la herramienta en formato JSON Schema,
        compatible con los modelos de LLM."""
        pass

    @abstractmethod
    async def dispatch(
        self, tool_name: str, arguments: Dict[str, Any], session_id: str
    ) -> Any:
        """
        Punto de entrada único para ejecutar la lógica de la herramienta.
        """
        pass
