import logging
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import JSONResponse

from app import db

from .schemas.whatsapp import WhatsAppWebhook, WhatsAppMessage
from .services.whatsapp_service import WhatsAppService
from .logging_config import setup_logging
from .dependencies import get_db, get_whatsapp_service
from .middleware import CorrelationIdMiddleware  # Importamos el middleware

setup_logging()
log = logging.getLogger("app.main")  # Logger para el main

app = FastAPI(title="WhatsApp Bot (Local MVP)")

app.add_middleware(CorrelationIdMiddleware)


@app.on_event("startup")
async def startup_event():
    # Limpiar base de datos para pruebas.
    db = get_db()

    await db["messages"].delete_many({})
    await db["idempotency_locks"].delete_many({})
    # remover app.log
    open("app.log", "w").close()


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook/whatsapp")
async def whatsapp_webhook(
    request: Request, service: WhatsAppService = Depends(get_whatsapp_service)
):
    payload = await request.json()
    log.info({"event": "webhook.received", "payload": payload})

    try:
        data = WhatsAppWebhook.model_validate(payload)

        if not (
            data.entry
            and data.entry[0].changes
            and data.entry[0].changes[0].value.messages
        ):
            log.warning({"event": "webhook.invalid_structure", "payload": payload})
            raise HTTPException(
                status_code=400, detail="Estructura de webhook inválida o sin mensajes."
            )

        first_msg: WhatsAppMessage = data.entry[0].changes[0].value.messages[0]

        result = await service.handle_incoming_message(first_msg)
        return JSONResponse(result)

    except Exception as e:
        log.error(f"Error procesando el webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=422, detail=f"Error al procesar el payload: {e}"
        )
