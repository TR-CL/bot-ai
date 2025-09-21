from pydantic import BaseModel, Field
from typing import List, Optional, Literal, Any


class WhatsAppText(BaseModel):
    body: str


class WhatsAppImage(BaseModel):
    id: str
    mime_type: Optional[str] = None
    caption: Optional[str] = None


class WhatsAppMessage(BaseModel):
    id: str
    from_number: str = Field(..., alias="from")
    timestamp: Optional[str] = None
    type: Literal["text", "image", "unsupported"] = "unsupported"
    text: Optional[WhatsAppText] = None
    image: Optional[WhatsAppImage] = None


class WhatsAppValue(BaseModel):
    messaging_product: Literal["whatsapp"] = "whatsapp"
    contacts: Optional[list] = None
    messages: Optional[List[WhatsAppMessage]] = None


class WhatsAppChange(BaseModel):
    value: WhatsAppValue
    field: str


class WhatsAppEntry(BaseModel):
    id: str
    changes: List[WhatsAppChange]


class WhatsAppWebhook(BaseModel):
    object: str
    entry: List[WhatsAppEntry]
