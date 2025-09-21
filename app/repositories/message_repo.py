from typing import Any, Dict, List, Optional
from datetime import datetime
from ..utils.prompt_loader import get_system_prompt


class MessageRepository:
    def __init__(self, db):
        self.col = db["messages"]

    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        tool_call_id: Optional[str] = None,
        raw_msg: Optional[Dict[str, Any]] = None,
        is_final_response: bool = False,
    ):
        """
        (HÍBRIDO) Guarda un mensaje en la base de datos con una estructura enriquecida
        para soportar el historial completo del modo nativo.
        """
        doc = {
            "session_id": session_id,
            "role": role,
            "content": content,
            "created_at": datetime.utcnow(),
        }
        if tool_calls:
            doc["tool_calls"] = tool_calls
        if tool_call_id:
            doc["tool_call_id"] = tool_call_id
        if raw_msg:
            doc["raw"] = raw_msg
        if is_final_response:
            doc["is_final"] = True

        await self.col.insert_one(doc)

    async def get_formatted_thread(
        self, session_id: str, limit: int = 30
    ) -> List[Dict[str, Any]]:
        """
        (HÍBRIDO) Recupera el historial de la BD y lo formatea exactamente como lo espera
        la API de Ollama (y OpenAI), incluyendo tool_calls.
        """
        cursor = (
            self.col.find({"session_id": session_id, "is_final": {"$ne": True}})
            .sort("created_at", 1)
            .limit(limit)
        )

        formatted_messages = [{"role": "system", "content": get_system_prompt()}]

        async for doc in cursor:
            message: Dict[str, Any] = {
                "role": doc["role"],
                "content": doc.get("content", ""),
            }

            if doc["role"] == "assistant" and "tool_calls" in doc:
                message["tool_calls"] = doc["tool_calls"]

            if doc["role"] == "tool" and "tool_call_id" in doc:
                message["tool_call_id"] = doc["tool_call_id"]
                if doc.get("raw", {}).get("name"):
                    message["name"] = doc["raw"]["name"]

            formatted_messages.append(message)

        return formatted_messages
