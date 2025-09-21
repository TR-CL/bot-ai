from functools import wraps
import logging
from ..schemas.whatsapp import WhatsAppMessage


def idempotency_check(func):
    """
    Decorator to prevent processing duplicate incoming messages.
    It now handles both text and image messages to generate a unique fingerprint.
    """

    @wraps(func)
    async def wrapper(self, msg: WhatsAppMessage, *args, **kwargs):
        session_id = msg.from_number
        content_for_fingerprint = ""

        # Lógica para manejar diferentes tipos de mensaje
        if msg.type == "text" and msg.text:
            content_for_fingerprint = msg.text.body.strip()
        elif msg.type == "image" and msg.image:
            # El ID de la imagen es único y perfecto para la idempotencia
            content_for_fingerprint = msg.image.id

        # Si no hay contenido para generar la huella, no podemos continuar
        if not content_for_fingerprint:
            logging.getLogger("app.decorators").warning(
                f"Could not generate fingerprint for message type '{msg.type}'. Ignoring."
            )
            return

        fingerprint = self.idempotency_repo.create_fingerprint(
            session_id, content_for_fingerprint
        )
        is_new = await self.idempotency_repo.check_and_set(fingerprint)

        if not is_new:
            logging.getLogger("app.decorators").warning(
                f"Duplicate fingerprint detected: {fingerprint}. Ignoring."
            )
            return

        return await func(self, msg, *args, **kwargs)

    return wrapper
