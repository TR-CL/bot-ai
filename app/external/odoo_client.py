import xmlrpc.client
import logging
from typing import Any, Dict, List, Optional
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

    # --- Helpers CRUD ---
    async def search_read(
        self, model: str, domain: List[Any], fields: List[str], limit: int = 0
    ) -> List[Dict[str, Any]]:
        kwargs = {"fields": fields, "limit": limit} if limit else {"fields": fields}
        return await self.execute_kw(model, "search_read", [domain], kwargs)

    async def create(self, model: str, vals: Dict[str, Any]) -> int:
        return await self.execute_kw(model, "create", [vals])
