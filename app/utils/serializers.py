from datetime import datetime, date
import math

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


def _sanitize_value(value):
    """
    Replaces NaN float values with None, which is JSON compliant (null).
    Returns the original value otherwise.
    """
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def slim_parts(items: list[dict]) -> list[dict]:
    out = []
    for d in items[:10]:
        models = d.get("models") or []
        m0 = models[0] if isinstance(models, list) and models else {}
        rng = (m0.get("range") or {}) if isinstance(m0, dict) else {}

        # We now sanitize each value before adding it to the final dict
        out.append(
            {
                "product_id": _sanitize_value(d.get("product_id")),
                "description": _sanitize_value(d.get("description")),
                "brand_piece": _sanitize_value(d.get("brand")),
                "oem": _sanitize_value(d.get("oem")),
                "vehicle_model": _sanitize_value(m0.get("model")),
                "year_start": _sanitize_value(rng.get("start")),
                "year_end": _sanitize_value(rng.get("end")),
                "stock": _sanitize_value(
                    (d.get("stocks") or {}).get("available")
                    if isinstance(d.get("stocks"), dict)
                    else d.get("stock")
                ),
                "price": _sanitize_value(d.get("price") or d.get("prices")),
            }
        )
    return out
