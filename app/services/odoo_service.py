# app/services/odoo_service.py

import logging
from typing import Any, Dict

import httpx
from ..config import settings
from ..decorators import retry_on_exception

log = logging.getLogger("app.services.odoo")


class OdooService:
    """
    Cliente para interactuar con la API JSON-RPC de Odoo.
    Se enfoca en crear leads (posibles clientes) en el módulo de CRM.
    """

    def __init__(self):
        # self.url = f"{settings.odoo_url}/jsonrpc"
        # self.db = settings.odoo_db
        # self.user = settings.odoo_user
        # self.password = settings.odoo_password
        # self._uid = None  # El ID de usuario se cachea después del login
        None

    async def _authenticate(self, client: httpx.AsyncClient) -> int:
        """
        Autentica contra Odoo y devuelve el user id (uid).
        Cachea el uid para no tener que autenticar en cada llamada.
        """
        if self._uid:
            return self._uid

        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "params": {
                "service": "common",
                "method": "login",
                "args": [self.db, self.user, self.password],
            },
        }
        response = await client.post(self.url, json=payload, timeout=10.0)
        response.raise_for_status()
        result = response.json()

        if result.get("error"):
            log.error(f"Error de autenticación en Odoo: {result['error']}")
            raise ConnectionRefusedError("No se pudo autenticar con Odoo.")

        uid = result.get("result")
        if not uid:
            raise ConnectionRefusedError("La autenticación en Odoo no devolvió un UID.")

        self._uid = uid
        log.info(f"Autenticación con Odoo exitosa. UID: {uid}")
        return uid

    @retry_on_exception(max_retries=2, delay=1, exception_to_catch=httpx.RequestError)
    async def create_lead(
        self, name: str, contact_phone: str, description: str
    ) -> Dict[str, Any]:
        """
        Crea un nuevo "Lead" o "Posible Cliente" en el CRM de Odoo.

        Args:
            name: Título del lead (ej: "Solicitud de repuesto desde WhatsApp").
            contact_phone: Número de WhatsApp del cliente.
            description: El historial del chat o la consulta del cliente.

        Returns:
            Un diccionario con el ID del lead creado o un error.
        """
        try:
            async with httpx.AsyncClient() as client:
                uid = await self._authenticate(client)

                payload = {
                    "jsonrpc": "2.0",
                    "method": "call",
                    "params": {
                        "service": "object",
                        "method": "execute_kw",
                        "args": [
                            self.db,
                            uid,
                            self.password,
                            "crm.lead",  # El modelo de Odoo para los leads
                            "create",
                            [
                                {
                                    "name": name,
                                    "phone": contact_phone,
                                    "description": description,
                                    "contact_name": f"Cliente WhatsApp {contact_phone}",
                                    "type": "lead",
                                }
                            ],
                        ],
                    },
                }

                response = await client.post(self.url, json=payload, timeout=15.0)
                response.raise_for_status()
                result = response.json()

                if "error" in result:
                    log.error(f"Error al crear lead en Odoo: {result['error']}")
                    return {"success": False, "error": result["error"]}

                lead_id = result.get("result")
                log.info(f"Lead creado exitosamente en Odoo con ID: {lead_id}")
                return {"success": True, "lead_id": lead_id}

        except Exception as e:
            log.exception("Excepción inesperada al intentar crear lead en Odoo.")
            return {"success": False, "error": str(e)}
