from pydantic import BaseModel, Field
from typing import List, Optional, Literal, Any


class WhatsAppText(BaseModel):
    body: str


class WhatsAppMessage(BaseModel):
    id: str
    from_number: str = Field(..., alias="from")  # More idiomatic Pydantic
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
