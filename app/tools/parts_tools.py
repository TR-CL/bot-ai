import inspect
from typing import Any, Dict, List, Optional
from pymongo import DESCENDING, TEXT
from motor.motor_asyncio import AsyncIOMotorDatabase
import logging

from app.tools.base import ToolInterface
from ..utils.serializers import slim_parts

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
                "engine": {
                    "type": "string",
                    "description": "El código del motor del vehículo (ej: 'G4GC').",
                },
                "limit": {"type": "integer", "default": 8},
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


class PartsTool(ToolInterface):
    """
    Herramienta optimizada para buscar repuestos en la base de datos,
    utilizando las mejores prácticas de MongoDB para un rendimiento de producción.
    """

    def __init__(self, db: AsyncIOMotorDatabase):
        self.col = db["products"]
        self.log = logging.getLogger("app.tools.parts")

    def get_specs(self) -> List[Dict[str, Any]]:
        """Devuelve las especificaciones para las dos funciones de esta herramienta."""
        return [DETAILS_SEARCH_TOOL_SPEC, OEM_SEARCH_TOOL_SPEC]

    async def ensure_indexes(self):
        """
        Asegura la existencia de índices optimizados para producción, basándose en el schema.
        - `TEXT` index: Para búsquedas de texto libre en campos relevantes.
        - `Compound` index: Para acelerar el filtrado por vehículo.
        """
        self.log.info("Asegurando índices de producción en la colección 'products'...")
        # Índice de texto enriquecido basado en el schema
        await self.col.create_index(
            [
                ("description", TEXT),
                ("features", TEXT),
                ("extras", TEXT),
                ("old_title", TEXT),
                ("oem", TEXT),
                ("oem_references", TEXT),
            ],
            name="text_search_idx",
            default_language="spanish",
        )
        await self.col.create_index(
            [
                ("models.brand", 1),
                ("models.model", 1),
                ("models.range.start", 1),
                ("models.range.end", 1),
            ],
            name="vehicle_compound_idx",
        )
        self.log.info("Índices de producción asegurados.")

    @staticmethod
    def _mk_regex(val: Optional[str]) -> Optional[Dict[str, Any]]:
        return {"$regex": val, "$options": "i"} if val else None

    async def dispatch(
        self, tool_name: str, arguments: Dict[str, Any], session_id: str
    ) -> Any:
        """
        El dispatcher ahora dirige a la función correcta de forma explícita,
        lo que es más claro que usar `inspect`.
        """
        self.log.info(
            {"event": "parts_tool.dispatch", "tool_name": tool_name, "args": arguments}
        )
        if tool_name == "search_parts_by_details":
            return await self._search_by_details(**arguments)
        elif tool_name == "search_parts_by_oem":
            return await self._search_by_oem(**arguments)
        else:
            raise ValueError(f"Función desconocida '{tool_name}' en PartsTool.")

    async def _search_by_oem(self, oem: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Búsqueda por OEM."""
        q = {
            "$or": [
                {"oem": {"$regex": f"^{oem}$", "$options": "i"}},
                {"oem_references": {"$regex": f"^{oem}$", "$options": "i"}},
            ]
        }
        self.log.debug({"event": "parts.by_oem", "query": q, "limit": limit})
        cur = self.col.find(q).limit(limit)
        results = [d async for d in cur]
        self.log.info(
            {
                "event": "parts.by_details.result",
                "count": len(results),
                "results_preview": slim_parts(results),
            }
        )
        return results

    async def _search_by_details(
        self,
        part_description: str,
        vehicle_model: str,
        vehicle_year: int,
        vehicle_brand: Optional[str] = None,
        engine: Optional[str] = None,
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        """Búsqueda semántica (por detalles)."""

        and_terms: List[Dict[str, Any]] = []
        if part_description:
            and_terms.append({"$text": {"$search": part_description}})

        elem_match_filters: Dict[str, Any] = {}
        if vehicle_brand:
            elem_match_filters["brand"] = {"$regex": vehicle_brand, "$options": "i"}

        model_query_parts = []
        if vehicle_model:
            model_query_parts.append(f"(?=.*{vehicle_model.strip()})")
        if engine:
            model_query_parts.append(f"(?=.*{engine.strip()})")

        if model_query_parts:
            combined_regex = "".join(model_query_parts)
            elem_match_filters["model"] = {"$regex": combined_regex, "$options": "i"}

        if vehicle_year:
            year_int = int(vehicle_year)
            elem_match_filters["range.start"] = {"$lte": year_int}
            elem_match_filters["$or"] = [
                {"range.end": {"$gte": year_int}},
                {"range.end": None},
            ]

        if elem_match_filters:
            and_terms.append({"models": {"$elemMatch": elem_match_filters}})

        q = {"$and": and_terms} if and_terms else {}
        if not q:
            return []

        self.log.info({"event": "parts.by_details.query", "query": str(q)})
        cur = self.col.find(q).sort("stocks.available", DESCENDING).limit(limit)
        results = [d async for d in cur]
        self.log.info(
            {
                "event": "parts.by_details.result",
                "count": len(results),
                "results_preview": slim_parts(results),
            }
        )
        return results
