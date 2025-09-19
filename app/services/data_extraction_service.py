import logging
import json
from typing import Dict, Any, List

from pydantic import BaseModel

from app.llm.base import LLMClient
from app.utils.prompt_loader import get_data_extraction_prompt


log = logging.getLogger("app.services.data_extraction")


class ExtractedPartData(BaseModel):
    """Schema para validar los datos extraídos por el LLM."""

    part_description: str | None = None
    vehicle_brand: str | None = None
    vehicle_model: str | None = None
    vehicle_year: int | None = None
    engine: str | None = None
    oem: str | None = None
    vin: str | None = None


class DataExtractionService:
    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        self.prompt = get_data_extraction_prompt()

    async def extract_data(
        self, user_query: str, history: List[Dict[str, Any]]
    ) -> ExtractedPartData:
        """
        Llama al LLM con un prompt específico para extraer datos estructurados
        del mensaje del usuario.
        """
        log.info({"event": "data_extraction.start", "user_query": user_query})

        messages = [
            {"role": "system", "content": self.prompt},
            {"role": "user", "content": user_query},
        ]

        # Usamos generate_json para forzar una salida JSON válida
        json_string = await self.llm.generate_json(messages)

        try:
            data = json.loads(json_string)
            validated_data = ExtractedPartData.model_validate(data)
            log.info(
                {
                    "event": "data_extraction.success",
                    "data": validated_data.model_dump(),
                }
            )
            return validated_data
        except (json.JSONDecodeError, Exception) as e:
            log.error(
                {
                    "event": "data_extraction.error",
                    "error": str(e),
                    "raw_output": json_string,
                }
            )
            # Devolver un objeto vacío si la extracción falla
            return ExtractedPartData()
