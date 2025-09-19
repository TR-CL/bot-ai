import inspect
from typing import Any, Dict, List, Optional
from pymongo import DESCENDING, TEXT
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
                "engine": {
                    "type": "string",
                    "description": "El código del motor del vehículo, si el cliente lo proporciona (ej: 'G4GC', 'EJ255').",
                },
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
    """
    Herramienta optimizada para buscar repuestos en la base de datos,
    utilizando las mejores prácticas de MongoDB para un rendimiento de producción.
    """

    def __init__(self, db: AsyncIOMotorDatabase):
        self.col = db["products"]
        self.log = logging.getLogger("app.tools.parts")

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

    async def _by_oem(self, oem: str, limit: int) -> List[Dict[str, Any]]:
        """Búsqueda por OEM mejorada: busca en el campo principal y en las referencias."""
        limit = int(limit or 8)
        # Busca una coincidencia exacta en el campo 'oem' O en el array 'oem_references'
        q = {
            "$or": [
                {"oem": {"$regex": f"^{oem}$", "$options": "i"}},
                {"oem_references": {"$regex": f"^{oem}$", "$options": "i"}},
            ]
        }
        self.log.debug({"event": "parts.by_oem", "query": q, "limit": limit})
        cur = self.col.find(q).limit(limit)
        return [d async for d in cur]

    async def _by_semantics(
        self,
        part_description: Optional[str],
        vehicle_brand: Optional[str],
        vehicle_model: Optional[str],
        vehicle_year: Optional[int],
        engine: Optional[str],
        limit: int,
    ) -> List[Dict[str, Any]]:
        limit = int(limit or 8)
        and_terms: List[Dict[str, Any]] = []

        if part_description:
            and_terms.append({"$text": {"$search": part_description}})

        elem_match_filters: Dict[str, Any] = {}

        # --- CORRECCIÓN DE SCHEMA: APUNTAR A 'models.brand' ---
        # Aunque el código anterior ya lo hacía implícitamente, lo dejamos explícito
        # para mayor claridad y alineación con tu feedback.
        if vehicle_brand:
            elem_match_filters["brand"] = self._mk_regex(vehicle_brand)

        # --- CORRECCIÓN DE LÓGICA: COMBINAR MODELO Y MOTOR ---
        if vehicle_model and engine:
            # Construye una regex que busque ambos términos en cualquier orden.
            # (?=.*elantra) y (?=.*g4gc) son "positive lookaheads".
            # Esto asegura que ambas palabras estén presentes en el campo "model".
            combined_regex = f"(?=.*{vehicle_model.strip()})(?=.*{engine.strip()})"
            self.log.info(
                f"Búsqueda combinada por modelo y motor con regex: {combined_regex}"
            )
            elem_match_filters["model"] = self._mk_regex(combined_regex)
        elif vehicle_model:
            elem_match_filters["model"] = self._mk_regex(vehicle_model)
        elif engine:
            # Permite buscar solo por motor si el modelo no está presente
            elem_match_filters["model"] = self._mk_regex(engine)
        # --- FIN DE LAS CORRECCIONES ---

        if vehicle_year is not None:
            # Asegurarse que el año sea un entero
            try:
                year_int = int(vehicle_year)
                elem_match_filters["range.start"] = {"$lte": year_int}
                elem_match_filters["$or"] = [
                    {"range.end": {"$gte": year_int}},
                    {"range.end": None},
                ]
            except (ValueError, TypeError):
                self.log.warning(
                    f"vehicle_year ('{vehicle_year}') no es un entero válido. Se ignora."
                )

        if elem_match_filters:
            and_terms.append({"models": {"$elemMatch": elem_match_filters}})

        q = {"$and": and_terms} if and_terms else {}
        self.log.info(
            {"event": "parts.by_semantics.query", "query": str(q)}
        )  # Convertir a str para evitar errores de logging
        if not q:
            return []

        cur = self.col.find(q).sort("stocks.available", DESCENDING).limit(limit)
        return [d async for d in cur]

    async def search_intelligent(
        self,
        part_description: str | None = None,
        vehicle_brand: str | None = None,
        vehicle_model: str | None = None,
        vehicle_year: int | None = None,
        engine: str | None = None,
        oem: str | None = None,
        vin: str | None = None,
        limit: int = 8,
        **_ignored,
    ) -> List[Dict[str, Any]]:
        self.log.info(
            {
                "event": "search_intelligent.received_args",
                "part_description": part_description,
                "vehicle_brand": vehicle_brand,
                "vehicle_model": vehicle_model,
                "vehicle_year": vehicle_year,
                "engine": engine,
                "oem": oem,
                "limit": limit,
            }
        )

        if oem and isinstance(oem, str) and oem.lower() != "nan":
            found = await self._by_oem(oem.strip(), limit)
            if found:
                self.log.info(
                    {"event": "search_intelligent.found_by_oem", "count": len(found)}
                )
                return found

        results = await self._by_semantics(
            part_description, vehicle_brand, vehicle_model, vehicle_year, engine, limit
        )

        self.log.info(
            {"event": "search_intelligent.found_by_semantics", "count": len(results)}
        )
        return results

    async def dispatch(self, name: str, arguments: Dict[str, Any]):
        if name in ("search_parts_by_details", "search_parts_by_oem"):
            sig = inspect.signature(self.search_intelligent)
            valid_args = {param.name for param in sig.parameters.values()}
            filtered_args = {k: v for k, v in arguments.items() if k in valid_args}

            unexpected_args = set(arguments.keys()) - valid_args
            if unexpected_args:
                self.log.warning(
                    {
                        "event": "dispatch.unexpected_args",
                        "tool_name": name,
                        "unexpected": list(unexpected_args),
                    }
                )

            return await self.search_intelligent(**filtered_args)

        raise ValueError(f"Tool not found: {name}")
