import hashlib
from datetime import datetime, timezone
import pymongo
from pymongo.errors import DuplicateKeyError


class IdempotencyRepository:
    def __init__(self, db):
        self.col = db["idempotency_locks"]

    async def ensure_indexes(self, ttl_seconds: int = 20):
        """Crea un índice único en el fingerprint y un índice TTL."""
        await self.col.create_index("fingerprint", unique=True)
        await self.col.create_index("createdAt", expireAfterSeconds=ttl_seconds)

    @staticmethod
    def create_fingerprint(session_id: str, content: str) -> str:
        """Crea una huella digital única para el usuario y el contenido."""
        raw = f"{session_id.strip()}:{content.strip().lower()}"
        return hashlib.sha256(raw.encode()).hexdigest()

    async def check_and_set(self, fingerprint: str) -> bool:
        """
        Intenta insertar el fingerprint. Devuelve True si es nuevo, False si es duplicado.
        """
        doc = {"fingerprint": fingerprint, "createdAt": datetime.now(timezone.utc)}
        try:
            await self.col.insert_one(doc)
            return True
        except DuplicateKeyError:
            return False
