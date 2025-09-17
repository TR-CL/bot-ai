import logging
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import JSONResponse

from .schemas.whatsapp import WhatsAppWebhook, WhatsAppMessage
from .services.whatsapp_service import WhatsAppService
from .logging_config import setup_logging
from .dependencies import get_whatsapp_service

setup_logging()

app = FastAPI(title="WhatsApp Bot (Local MVP)")


@app.on_event("startup")
async def startup_event():
    pass


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook/whatsapp")
async def whatsapp_webhook(
    request: Request, service: WhatsAppService = Depends(get_whatsapp_service)
):
    """
    Este endpoint ahora inyecta el WhatsAppService directamente.
    FastAPI se encarga de construir el servicio con todas sus dependencias.
    """
    payload = await request.json()
    try:
        data = WhatsAppWebhook.model_validate(payload)

        # Nos aseguramos de que hay un mensaje para procesar
        if not (
            data.entry
            and data.entry[0].changes
            and data.entry[0].changes[0].value.messages
        ):
            raise HTTPException(
                status_code=400, detail="Estructura de webhook inválida o sin mensajes."
            )

        first_msg: WhatsAppMessage = data.entry[0].changes[0].value.messages[0]

        result = await service.handle_incoming_message(first_msg)
        return JSONResponse(result)

    except Exception as e:
        logging.getLogger("app.main").error(
            f"Error procesando el webhook: {e}", exc_info=True
        )
        raise HTTPException(
            status_code=422, detail=f"Error al procesar el payload: {e}"
        )
