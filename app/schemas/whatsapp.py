from pydantic import BaseModel
from typing import List, Optional, Literal, Any


class WhatsAppText(BaseModel):
    body: str


class WhatsAppMessage(BaseModel):
    id: str
    from_: str | None = None
    timestamp: Optional[str] = None
    type: Literal["text"] = "text"
    text: WhatsAppText


class WhatsAppValue(BaseModel):
    messaging_product: Literal["whatsapp"] = "whatsapp"
    contacts: Optional[list] = None
    messages: List[WhatsAppMessage]


class WhatsAppChange(BaseModel):
    value: WhatsAppValue
    field: str


class WhatsAppEntry(BaseModel):
    id: str
    changes: List[WhatsAppChange]


class WhatsAppWebhook(BaseModel):
    object: str
    entry: List[WhatsAppEntry]

    @classmethod
    def from_raw(cls, payload: Any) -> "WhatsAppWebhook":
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                messages = value.get("messages", [])
                for m in messages:
                    if "from" in m:
                        m["from_"] = m.pop("from")
        return cls.model_validate(payload)
