from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional, Literal

# Define las acciones explícitas que el agente puede tomar.
ActionType = Literal["RUN_TOOL", "RESPOND_USER", "ASK_USER", "CREATE_LEAD"]


class Plan(BaseModel):
    """
    Representa la próxima acción que el Planner ha decidido.
    Es un contrato estricto para la salida del LLM.
    """

    action: ActionType
    tool_name: Optional[str] = None
    parameters: Dict[str, Any] = Field(default_factory=dict)
    message_to_user: Optional[str] = None
    reasoning: str


class AgentState(BaseModel):
    """
    El 'cuaderno' del agente. Encapsula todo el contexto de la conversación
    y el progreso del agente para resolver la consulta.
    """

    user_query: str
    history: List[Dict[str, Any]] = Field(default_factory=list)

    # Almacena los datos estructurados extraídos del user_query.
    extracted_data: Dict[str, Any] = Field(default_factory=dict)

    observations: List[str] = Field(default_factory=list)

    # Políticas para controlar el bucle
    steps_taken: int = 0
    max_steps: int = 5  # Freno de seguridad para evitar loops infinitos
