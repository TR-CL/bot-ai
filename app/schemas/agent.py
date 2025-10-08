from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    """
    Representa una única llamada a una herramienta que el Planificador ha decidido ejecutar.
    Este es el contrato de entrada para el ToolRunner.
    """

    name: str = Field(..., description="El nombre exacto de la herramienta a invocar.")
    arguments: Dict[str, Any] = Field(
        default_factory=dict,
        description="Un diccionario con los argumentos a pasar a la herramienta.",
    )


class Plan(BaseModel):
    """
    La salida estructurada del Planificador (Planner).
    Contiene el razonamiento del LLM y una lista de acciones (ToolCall) a ejecutar.
    """

    reasoning: str = Field(
        ...,
        description="Una explicación en lenguaje natural del LLM sobre por qué eligió estas herramientas.",
    )
    tool_calls: List[ToolCall] = Field(
        default_factory=list,
        description="La lista de herramientas que deben ser ejecutadas por el ToolRunner.",
    )


class ToolResult(BaseModel):
    """
    El resultado de la ejecución de una única herramienta.
    Este objeto es generado por el ToolRunner para cada ToolCall.
    """

    tool_name: str = Field(
        ..., description="El nombre de la herramienta que se ejecutó."
    )
    success: bool = Field(
        ..., description="True si la ejecución fue exitosa, False en caso contrario."
    )
    output: str = Field(
        ...,
        description="El resultado de la herramienta, serializado como una cadena de texto (generalmente JSON).",
    )
    error: Optional[str] = Field(
        default=None, description="El mensaje de error si la ejecución falló."
    )


class ExecutionReport(BaseModel):
    """
    Un informe completo que agrupa todos los ToolResult de un ciclo de ejecución.
    Es la salida del ToolRunner y la entrada principal para el Responder.
    """

    results: List[ToolResult] = Field(
        default_factory=list,
        description="La lista de resultados para cada herramienta ejecutada.",
    )
