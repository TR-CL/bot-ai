from typing import Any, Dict, List, Optional
from pymongo import DESCENDING
from motor.motor_asyncio import AsyncIOMotorDatabase
import logging

DETAILS_SEARCH_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "search_parts_by_details",
        "description": "Busca repuestos por descripción, modelo y año. Úsalo cuando NO tengas un número de parte OEM.",
        "parameters": {
            "type": "object",
            "properties": {
                "part_description": {"type": "string"},
                "vehicle_brand": {"type": "string"},
                "vehicle_model": {"type": "string"},
                "vehicle_year": {"type": "integer"},
                "oem": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 8},
            },
            "required": ["part_description", "vehicle_model", "vehicle_year"],
        },
    },
}

OEM_SEARCH_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "search_parts_by_oem",
        "description": "Busca un repuesto EXACTO usando su número de parte (OEM). Es la forma más precisa de buscar.",
        "parameters": {
            "type": "object",
            "properties": {
                "oem": {
                    "type": "string",
                    "description": "El número de parte OEM del repuesto.",
                },
            },
            "required": ["oem"],
        },
    },
}


class PartsTool:
    def __init__(self, db: AsyncIOMotorDatabase):
        self.col = db["products"]
        self.log = logging.getLogger("app.tools.parts")

    async def ensure_indexes(self):
        await self.col.create_index("oem", unique=False)
        await self.col.create_index("models.brand", unique=False)
        await self.col.create_index("models.model", unique=False)
        await self.col.create_index("models.range.start", unique=False)
        await self.col.create_index("models.range.end", unique=False)

    # ---------- helpers ----------
    @staticmethod
    def _mk_regex(val: Optional[str]) -> Optional[Dict[str, Any]]:
        return {"$regex": val, "$options": "i"} if val else None

    async def _by_oem(self, oem: str, limit: int) -> List[Dict[str, Any]]:
        limit = int(limit or 8)
        q = {"oem": {"$regex": f"^{oem}$", "$options": "i"}}
        self.log.debug({"event": "parts.by_oem", "oem": oem, "limit": limit})
        cur = self.col.find(q).limit(limit)
        return [d async for d in cur]

    async def _by_semantics(
        self,
        part_description: Optional[str],
        vehicle_brand: Optional[str],
        vehicle_model: Optional[str],
        vehicle_year: Optional[int],
        limit: int,
    ) -> List[Dict[str, Any]]:
        limit = int(limit or 8)
        and_terms: List[Dict[str, Any]] = []

        used_text = False
        if part_description and len(part_description.split()) >= 2:
            used_text = True
            text_q = {"$text": {"$search": part_description}}
            and_terms.append(text_q)
            if vehicle_brand:
                and_terms.append({"models.brand": self._mk_regex(vehicle_brand)})
            q = {"$and": and_terms} if and_terms else text_q
            cur = self.col.find(q, {"score": {"$meta": "textScore"}})
            cur = cur.sort(
                [("score", {"$meta": "textScore"}), ("stocks.available", DESCENDING)]
            ).limit(limit)
            res = [d async for d in cur]
            if res:
                return res

        # Fallback a regex si no usamos $text o no devolvió resultados
        and_terms = []
        if not used_text and part_description:
            and_terms.append({"description": self._mk_regex(part_description)})
        if vehicle_brand:
            and_terms.append({"models.brand": self._mk_regex(vehicle_brand)})

        # Compatibilidad por modelo/año
        model_filters: List[Dict[str, Any]] = []
        if vehicle_model:
            for kw in vehicle_model.split():
                model_filters.append({"models.model": self._mk_regex(kw)})
        if vehicle_year is not None:
            model_filters.append({"models.range.start": {"$lte": vehicle_year}})
            model_filters.append(
                {
                    "$or": [
                        {"models.range.end": {"$gte": vehicle_year}},
                        {"models.range.end": None},
                        {"models.range.end": {"$exists": False}},
                    ]
                }
            )
        if model_filters:
            and_terms.extend(model_filters)

        q = {"$and": and_terms} if and_terms else {}
        if not q:
            return []
        cur = self.col.find(q).limit(limit)
        return [d async for d in cur]

    # ---------- API principal ----------
    async def search_intelligent(
        self,
        part_description: str | None = None,
        vehicle_brand: str | None = None,
        vehicle_model: str | None = None,
        vehicle_year: int | None = None,
        oem: str | None = None,
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        if oem and isinstance(oem, str) and oem.lower() != "nan":
            found = await self._by_oem(oem.strip(), limit)
            if found:
                return found

        return await self._by_semantics(
            part_description, vehicle_brand, vehicle_model, vehicle_year, limit
        )

    async def dispatch(self, name: str, arguments: Dict[str, Any]):
        if name in ("search_parts_by_details", "search_parts_by_oem"):
            return await self.search_intelligent(**arguments)
        raise ValueError(f"Tool not found: {name}")
