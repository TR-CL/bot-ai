from contextvars import ContextVar
from typing import Optional

# Estas variables de contexto estarán disponibles en todo el ciclo de vida de una solicitud.
# Se inicializan con un valor por defecto para evitar errores si se acceden fuera de una solicitud.
correlation_id_var: ContextVar[Optional[str]] = ContextVar(
    "correlation_id", default=None
)
session_id_var: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
