from datetime import datetime, date

try:
    from bson import ObjectId
except Exception:
    ObjectId = tuple()


def json_default(o):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if ObjectId and isinstance(o, ObjectId):
        return str(o)
    return str(o)


def slim_parts(items: list[dict]) -> list[dict]:
    out = []
    for d in items[:10]:
        models = d.get("models") or []
        m0 = models[0] if isinstance(models, list) and models else {}
        rng = (m0.get("range") or {}) if isinstance(m0, dict) else {}
        out.append(
            {
                "product_id": d.get("product_id"),
                "description": d.get("description"),
                "brand_piece": d.get("brand"),
                "oem": d.get("oem"),
                "vehicle_model": m0.get("model"),
                "year_start": rng.get("start"),
                "year_end": rng.get("end"),
                "stock": (
                    (d.get("stocks") or {}).get("available")
                    if isinstance(d.get("stocks"), dict)
                    else d.get("stock")
                ),
                "price": d.get("price") or d.get("prices"),
            }
        )
    return out
