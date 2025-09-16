import os
import asyncio
import json
import argparse
from motor.motor_asyncio import AsyncIOMotorClient

from app.tools.parts_tools import PartsTool
from app.config import settings


async def main():
    parser = argparse.ArgumentParser(
        description="Smoke test de PartsTool.search_intelligent"
    )
    parser.add_argument("--oem", type=str, default=None)
    parser.add_argument("--part", dest="part_description", type=str, default=None)
    parser.add_argument("--brand", dest="vehicle_brand", type=str, default=None)
    parser.add_argument("--model", dest="vehicle_model", type=str, default=None)
    parser.add_argument("--year", dest="vehicle_year", type=int, default=None)
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args()

    mongo_uri = (
        os.getenv("MONGO_URI", settings.mongo_uri)
        if hasattr(settings, "mongo_uri")
        else os.getenv("MONGO_URI", "mongodb://localhost:27017")
    )
    mongo_db = (
        os.getenv("MONGO_DB", settings.mongo_db)
        if hasattr(settings, "mongo_db")
        else os.getenv("MONGO_DB", "whatsapp_bot")
    )

    client = AsyncIOMotorClient(mongo_uri)
    db = client[mongo_db]

    tool = PartsTool(db)
    await tool.ensure_indexes()

    results = await tool.search_intelligent(
        part_description=args.part_description,
        vehicle_brand=args.vehicle_brand,
        vehicle_model=args.vehicle_model,
        vehicle_year=args.vehicle_year,
        oem=args.oem,
        limit=args.limit,
    )

    # Salida amigable (no volcamos documentos completos si tienen muchas claves)
    def slim(doc):
        return {
            "product_id": doc.get("product_id"),
            "description": doc.get("description"),
            "brand_piece": doc.get("brand"),
            "oem": doc.get("oem"),
            "first_model": (
                (doc.get("models") or [{}])[0]
                if isinstance(doc.get("models"), list) and doc.get("models")
                else None
            ),
        }

    print(json.dumps([slim(r) for r in results], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
