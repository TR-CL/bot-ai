import uuid
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from .context import correlation_id_var


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware que genera un ID de correlación único para cada solicitud entrante
    y lo almacena en una variable de contexto.
    """

    async def dispatch(self, request: Request, call_next):
        # Genera un ID único para la solicitud. `req_` es un prefijo común.
        correlation_id = f"req_{uuid.uuid4()}"

        # Establece el valor en la variable de contexto.
        # El token devuelto se usa para restaurar el contexto anterior al final.
        token = correlation_id_var.set(correlation_id)

        # Procesa la solicitud. Ahora, cualquier log dentro de `call_next`
        # tendrá acceso a este ID.
        response = await call_next(request)

        # Añade el ID a las cabeceras de la respuesta, una buena práctica
        # para que los clientes también puedan rastrear las solicitudes.
        response.headers["X-Correlation-ID"] = correlation_id

        # Restaura el contexto para evitar "fugas" entre solicitudes.
        correlation_id_var.reset(token)

        return response
