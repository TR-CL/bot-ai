import logging
from fastapi import (
    FastAPI,
    Request,
    Depends,
    HTTPException,
    Response,
    status,
    Query,
    BackgroundTasks,
)

from .config import settings
from .services.whatsapp_service import WhatsAppService
from .logging_config import setup_logging
from .dependencies import get_db, get_whatsapp_service
from .middleware import CorrelationIdMiddleware

setup_logging()
log = logging.getLogger("app.main")

app = FastAPI(title="WhatsApp Bot (Local MVP)")

app.add_middleware(CorrelationIdMiddleware)


@app.on_event("startup")
async def startup_event():
    # Limpiar base de datos para pruebas.
    # Limpia todos los datos al iniciar la aplicacion. Para evitar historial basura.
    db = get_db()

    await db["messages"].delete_many({})
    await db["idempotency_locks"].delete_many({})
    # remover app.log
    open("app.log", "w").close()


@app.get("/health")
async def health():
    return {"status": "ok"}


# --- Endpoints de Webhook para WhatsApp ---


@app.get("/webhook")
def verify_webhook(
    mode: str = Query(..., alias="hub.mode"),
    token: str = Query(..., alias="hub.verify_token"),
    challenge: str = Query(..., alias="hub.challenge"),
):
    """
    Endpoint para la verificación inicial del webhook de Meta.
    Responde al challenge si el token de verificación es correcto.
    """
    if mode == "subscribe" and token == settings.whatsapp_verify_token:
        log.info("VERIFY_WEBHOOK: Verificación exitosa.")
        return Response(content=challenge, status_code=status.HTTP_200_OK)
    else:
        log.warning(f"VERIFY_WEBHOOK: Falló la verificación. Token recibido: '{token}'")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token de verificación inválido.",
        )


@app.post("/webhook")
async def whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    service: WhatsAppService = Depends(get_whatsapp_service),
):
    """
    Endpoint que recibe los mensajes de WhatsApp.
    Responde inmediatamente con 200 OK y procesa el mensaje en segundo plano.
    """
    payload = await request.json()
    log.info({"event": "webhook.received", "payload_snippet": str(payload)[:250]})

    # Añadimos la tarea de procesamiento a la cola de fondo.
    # Esto libera el hilo principal para responder a WhatsApp inmediatamente.
    background_tasks.add_task(service.process_webhook_payload, payload)

    # Respondemos 200 OK para confirmar la recepción.
    return Response(status_code=status.HTTP_200_OK)
