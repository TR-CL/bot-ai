import os
import asyncio
import json
import argparse
from motor.motor_asyncio import AsyncIOMotorClient

from app.tools.parts_tools import PartsTool
from app.config import settings


async def main():
    parser = argparse.ArgumentParser(
        description="Smoke test para los métodos de búsqueda de PartsTool."
    )
    parser.add_argument("--oem", type=str, help="Busca por OEM.")
    parser.add_argument(
        "--part", dest="part_description", type=str, help="Descripción de la pieza."
    )
    parser.add_argument(
        "--brand", dest="vehicle_brand", type=str, help="Marca del vehículo."
    )
    parser.add_argument(
        "--model", dest="vehicle_model", type=str, help="Modelo del vehículo."
    )
    parser.add_argument(
        "--year", dest="vehicle_year", type=int, help="Año del vehículo."
    )
    parser.add_argument("--limit", type=int, default=5, help="Límite de resultados.")
    args = parser.parse_args()

    mongo_uri = settings.mongo_uri
    mongo_db = settings.mongo_db

    client = AsyncIOMotorClient(mongo_uri)
    db = client[mongo_db]
    tool = PartsTool(db)
    await tool.ensure_indexes()

    results = []
    if args.oem:
        print(f"Buscando por OEM: {args.oem}")
        results = await tool._search_by_oem(oem=args.oem, limit=args.limit)
    elif args.part_description and args.vehicle_model and args.vehicle_year:
        print("Buscando por detalles...")
        results = await tool._search_by_details(
            part_description=args.part_description,
            vehicle_brand=args.vehicle_brand,
            vehicle_model=args.vehicle_model,
            vehicle_year=args.vehicle_year,
            limit=args.limit,
        )
    else:
        print(
            "Por favor, proporciona un --oem o la combinación de --part, --model y --year."
        )
        return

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
