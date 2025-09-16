from typing import Any, Dict, List
from datetime import datetime


class MessageRepository:
    def __init__(self, db):
        self.col = db["messages"]

    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        raw: Dict[str, Any] | None = None,
    ):
        doc = {
            "session_id": session_id,
            "role": role,  # "user" | "assistant" | "tool"
            "content": content,
            "raw": raw or {},
            "created_at": datetime.utcnow(),
        }
        await self.col.insert_one(doc)

    async def get_thread(
        self, session_id: str, limit: int = 30
    ) -> List[Dict[str, Any]]:
        cursor = (
            self.col.find({"session_id": session_id}).sort("created_at", 1).limit(limit)
        )
        return [d async for d in cursor]
