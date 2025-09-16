from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from .db import get_db
from .schemas.whatsapp import WhatsAppWebhook
from .services.whatsapp_service import WhatsAppService
from .logging_config import setup_logging

app = FastAPI(title="WhatsApp Bot (Local MVP)")


@app.on_event("startup")
async def startup_event():
    setup_logging()
    db = await get_db()
    app.state.whatsapp_service = WhatsAppService(db)
    await app.state.whatsapp_service.ensure_ready()


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook/whatsapp")
async def whatsapp_webhook(request: Request):
    payload = await request.json()
    data = WhatsAppWebhook.from_raw(payload)

    first_msg = data.entry[0].changes[0].value.messages[0]

    service: WhatsAppService = app.state.whatsapp_service
    result = await service.handle_incoming_message(first_msg.model_dump())
    return JSONResponse(result)
