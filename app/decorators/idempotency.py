from functools import wraps
import logging


def idempotency_check(func):
    @wraps(func)
    async def wrapper(self, whatsapp_msg, *args, **kwargs):
        session_id = whatsapp_msg.get("from_") or whatsapp_msg.get("from") or "unknown"
        body = whatsapp_msg.get("text", {}).get("body", "").strip()

        fingerprint = self.idempotency_repo.create_fingerprint(session_id, body)
        is_new = await self.idempotency_repo.check_and_set(fingerprint)

        if not is_new:
            logging.getLogger("app.decorators").warning(
                f"Duplicate fingerprint: {fingerprint}. Ignoring."
            )
            return {"ok": True, "reply": {"status": "ignored_duplicate_content"}}

        return await func(self, whatsapp_msg, *args, **kwargs)

    return wrapper
