from typing import Any, Dict, List, Optional
import httpx

from app.services.base import BaseService

from ..config import settings
from ..decorators import retry_on_exception, log_execution


class OdooService(BaseService):  # Hereda de BaseService
    """
    Capa de servicio que abstrae la complejidad de la API de Odoo.
    Actúa como una fachada, exponiendo métodos de negocio claros
    y manejando la comunicación, autenticación y errores internamente.
    """

    def __init__(self):
        super().__init__()  # Llama al constructor de la clase base para inicializar el logger
        # --- LÓGICA DE SIMULACIÓN MEJORADA ---
        # Ahora se controla desde las variables de entorno
        self.is_simulation = settings.odoo_simulation_mode
        if self.is_simulation:
            self.log.warning("OdooService está operando en MODO SIMULACIÓN.")
        else:
            self.log.info("OdooService está operando en MODO REAL.")
            # Configuración para una conexión real a Odoo
            # self.url = f"{settings.odoo_url}/jsonrpc"
            # self.db = settings.odoo_db
            # self.user = settings.odoo_user
            # self.password = settings.odoo_password
            # self._uid = None

    @retry_on_exception(max_retries=2, delay=1, exception_to_catch=httpx.RequestError)
    async def _rpc_call(self, service: str, method: str, args: list) -> Dict[str, Any]:
        """
        Método central para realizar llamadas JSON-RPC a Odoo.
        Maneja la autenticación y la estructura de la petición.
        """
        if self.is_simulation:
            # Lógica de simulación para no requerir conexión
            self.log.info(
                f"SIMULACIÓN de llamada RPC: service={service}, method={method}"
            )
            if method == "search_read" and args[0] == "res.partner":
                return []  # Simula que el contacto no existe
            if method == "create" and args[0] == "res.partner":
                return 999  # Simula creación de contacto
            if method == "create" and args[0] == "crm.lead":
                return 123  # Simula creación de oportunidad
            if method == "create" and args[0] == "sale.order":
                return 456  # Simula creación de cotización
            return {}

        # Lógica real (descomentar cuando se use)
        # async with httpx.AsyncClient() as client:
        #     if not self._uid:
        #         # Lógica de autenticación...
        #         pass

        #     payload = { ... }
        #     response = await client.post(self.url, json=payload, timeout=15.0)
        #     response.raise_for_status()
        #     result = response.json()
        #     if "error" in result:
        #         log.error(f"Error RPC Odoo: {result['error']}")
        #         raise ConnectionError(f"Error en API Odoo: {result['error']}")
        #     return result.get("result")
        return {}

    @log_execution
    async def _find_or_create_partner(
        self, phone: str, name: Optional[str] = None
    ) -> int:
        """
        Busca un contacto por teléfono. Si no lo encuentra, lo crea.
        Devuelve el ID del partner en Odoo.
        """
        search_domain = [("phone", "=", phone)]
        fields = ["id", "name"]
        partners = await self._rpc_call(
            "object",
            "execute_kw",
            [
                "res.partner",
                "search_read",
                [search_domain],
                {"fields": fields, "limit": 1},
            ],
        )

        if partners:
            partner_id = partners[0]["id"]
            self.log.info(f"Contacto encontrado en Odoo con ID: {partner_id}")
            return partner_id

        self.log.info(
            f"Contacto con teléfono {phone} no encontrado. Creando uno nuevo."
        )
        partner_data = {
            "name": name or f"Cliente WhatsApp {phone}",
            "phone": phone,
        }
        new_partner_id = await self._rpc_call(
            "object", "execute_kw", ["res.partner", "create", [partner_data]]
        )
        self.log.info(f"Nuevo contacto creado en Odoo con ID: {new_partner_id}")
        return new_partner_id

    @log_execution
    async def create_opportunity_for_assistance(
        self, customer_query: str, customer_phone: str, chat_summary: str
    ) -> Dict[str, Any]:
        """
        Orquesta el flujo completo para crear una oportunidad de venta
        cuando el bot necesita escalar a un humano.
        """
        try:
            partner_id = await self._find_or_create_partner(phone=customer_phone)

            title = f"Solicitud WhatsApp: {customer_query[:40]}..."
            description = (
                f"Consulta Original del Cliente:\n---\n{customer_query}\n---\n\n"
                f"Resumen de la Interacción del Bot:\n---\n{chat_summary}\n---\n\n"
                f"Contacto: {customer_phone}"
            )

            opportunity_data = {
                "name": title,
                "partner_id": partner_id,
                "type": "opportunity",
                "description": description,
            }

            opportunity_id = await self._rpc_call(
                "object", "execute_kw", ["crm.lead", "create", [opportunity_data]]
            )

            self.log.info(
                f"Oportunidad creada con ID: {opportunity_id} para el partner ID: {partner_id}"
            )
            return {"success": True, "opportunity_id": opportunity_id}

        except Exception as e:
            self.log.exception("Error al crear la oportunidad de asistencia.")
            return {"success": False, "error": str(e)}

    @log_execution
    async def create_quotation(
        self, customer_phone: str, products: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Orquesta el flujo para crear una cotización en estado de borrador.
        """
        # (Lógica futura) Aquí se necesitaría un paso para mapear
        # el 'product_id' de tu DB al 'id' del producto en Odoo.
        # Por ahora, se asume un mapeo 1:1 o se usan placeholders.
        self.log.info(
            f"Iniciando creación de cotización para {customer_phone} con {len(products)} productos."
        )

        try:
            partner_id = await self._find_or_create_partner(phone=customer_phone)

            order_lines = []
            for item in products:
                # En un caso real, buscarías el producto en Odoo aquí
                # odoo_product_id = await self._find_odoo_product(item['product_id'])
                order_lines.append(
                    (
                        0,
                        0,
                        {
                            "product_id": 1,  # Placeholder - ID del producto en Odoo
                            "product_uom_qty": item.get("quantity", 1),
                        },
                    )
                )

            quotation_data = {
                "partner_id": partner_id,
                "order_line": order_lines,
                "state": "draft",
            }

            quotation_id = await self._rpc_call(
                "object", "execute_kw", ["sale.order", "create", [quotation_data]]
            )

            # En Odoo real, se obtendría el access_token para construir la URL
            quotation_url = f"https://{settings.stage}.odoo.com/my/orders/{quotation_id}?access_token=SIMULATED_TOKEN"

            self.log.info(f"Cotización creada con ID: {quotation_id}")
            return {
                "success": True,
                "quotation_id": quotation_id,
                "quotation_url": quotation_url,
            }

        except Exception as e:
            self.log.exception("Error al crear la cotización.")
            return {"success": False, "error": str(e)}
