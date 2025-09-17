from functools import wraps
import logging
from ..schemas.whatsapp import WhatsAppMessage


def idempotency_check(func):
    """
    Decorator to prevent processing duplicate incoming messages.
    Adapted to receive the Pydantic model directly.
    """

    @wraps(func)
    async def wrapper(self, msg: WhatsAppMessage, *args, **kwargs):
        session_id = msg.from_number
        body = msg.text.body.strip()

        fingerprint = self.idempotency_repo.create_fingerprint(session_id, body)
        is_new = await self.idempotency_repo.check_and_set(fingerprint)

        if not is_new:
            logging.getLogger("app.decorators").warning(
                f"Duplicate fingerprint detected: {fingerprint}. Ignoring."
            )
            return {"ok": True, "reply": {"status": "ignored_duplicate_content"}}

        return await func(self, msg, *args, **kwargs)

    return wrapper
