import xmlrpc.client
import logging
from typing import Any, Dict, List, Optional, Set
import httpx
from ..config import settings

log = logging.getLogger("app.llm.odoo_client")


class OdooClient:
    """
    Cliente asíncrono para la API XML-RPC de Odoo, adaptado para FastAPI.
    """

    def __init__(self):
        self.url = settings.odoo_url
        self.db = settings.odoo_db
        self.username = settings.odoo_username
        self.password = settings.odoo_password
        self._uid: Optional[int] = None
        self._client = httpx.AsyncClient(timeout=30.0)
        self._fields_cache: Dict[str, Set[str]] = {}

        if not all([self.url, self.db, self.username, self.password]):
            raise ValueError("Faltan una o más configuraciones de Odoo en el entorno.")

        if self.url is None:
            raise ValueError("La configuración 'odoo_url' no puede ser None.")

        self.common_url = f"{self.url.rstrip('/')}/xmlrpc/2/common"
        self.object_url = f"{self.url.rstrip('/')}/xmlrpc/2/object"

    async def _get_uid(self) -> int:
        """Autentica y cachea el UID del usuario."""
        if self._uid is not None:
            return self._uid

        params = (self.db, self.username, self.password, {})
        payload = xmlrpc.client.dumps(params, "authenticate")

        response = await self._client.post(
            self.common_url, content=payload, headers={"Content-Type": "text/xml"}
        )
        response.raise_for_status()

        result = xmlrpc.client.loads(response.content)[0][0]
        if not result:
            raise ConnectionRefusedError("Autenticación en Odoo falló.")

        if not isinstance(result, int):
            raise TypeError(f"El UID recibido no es un entero: {type(result).__name__}")

        self._uid = result
        log.info(f"Autenticación con Odoo exitosa. UID: {self._uid}")
        return self._uid

    async def execute_kw(
        self,
        model: str,
        method: str,
        args: List[Any],
        kwargs: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Wrapper genérico para ejecutar un método en un modelo de Odoo."""
        uid = await self._get_uid()
        params = (self.db, uid, self.password, model, method, args, kwargs or {})
        payload = xmlrpc.client.dumps(params, "execute_kw")

        response = await self._client.post(
            self.object_url, content=payload, headers={"Content-Type": "text/xml"}
        )
        response.raise_for_status()

        result = xmlrpc.client.loads(response.content)[0][0]
        if isinstance(result, dict) and result.get("faultCode"):
            raise Exception(f"Error en Odoo: {result.get('faultString')}")

        return result

    async def _get_model_fields(self, model: str) -> Set[str]:
        """Cache and return the field names available for a model."""
        if model in self._fields_cache:
            return self._fields_cache[model]

        fields_meta = await self.execute_kw(model, "fields_get", [[]])
        self._fields_cache[model] = set(fields_meta.keys())
        return self._fields_cache[model]

    # --- Helpers CRUD ---
    async def search_read(
        self, model: str, domain: List[Any], fields: List[str], limit: int = 0
    ) -> List[Dict[str, Any]]:
        kwargs = {"fields": fields, "limit": limit} if limit else {"fields": fields}
        return await self.execute_kw(model, "search_read", [domain], kwargs)

    async def create(self, model: str, vals: Dict[str, Any]) -> int:
        return await self.execute_kw(model, "create", [vals])

    async def search_products(
        self,
        *,
        name: Optional[str] = None,
        reference: Optional[str] = None,
        oem: Optional[str] = None,
        limit: int = 5,
        model: str = "product.product",
        fields: Optional[List[str]] = None,
        oem_fields: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Busca productos por nombre, referencia interna u OEM en el modelo indicado.
        """
        if not any([name, reference, oem]):
            raise ValueError("Proporciona al menos un criterio de búsqueda.")

        model_fields = await self._get_model_fields(model)

        def _clean(value: Optional[str]) -> Optional[str]:
            return value.strip() if value and value.strip() else None

        clean_name = _clean(name)
        clean_reference = _clean(reference)
        clean_oem = _clean(oem)

        domain_parts: List[Any] = []

        if clean_name and "name" in model_fields:
            domain_parts.append(("name", "ilike", clean_name))

        if clean_reference and "default_code" in model_fields:
            domain_parts.append(("default_code", "ilike", clean_reference))

        available_oem_fields: List[str] = []
        if clean_oem:
            candidates = oem_fields or ["x_studio_oem", "manufacturer_pref", "barcode"]
            for field_name in candidates:
                if field_name in model_fields:
                    domain_parts.append((field_name, "ilike", clean_oem))
                    available_oem_fields.append(field_name)

        if not domain_parts:
            raise ValueError(
                "Ninguno de los criterios proporcionados está disponible en el modelo."
            )

        if len(domain_parts) == 1:
            domain: Any = [domain_parts[0]]
        else:
            domain_expr: Any = domain_parts[0]
            for condition in domain_parts[1:]:
                domain_expr = ["|", domain_expr, condition]
            domain = domain_expr

        base_fields = fields or ["id", "name", "default_code"]
        read_fields = list(dict.fromkeys(base_fields + available_oem_fields))
        filtered_fields = [f for f in read_fields if f in model_fields or f == "id"]
        if not filtered_fields:
            filtered_fields = ["id", "name"]

        log.debug(
            {
                "event": "odoo.search_products",
                "model": model,
                "domain": domain,
                "fields": filtered_fields,
                "limit": limit,
            }
        )

        return await self.search_read(model, domain, filtered_fields, limit=limit)
