import logging
from typing import Any, Dict, Optional

from app.decorators.logging import log_execution
from app.external.odoo_client import OdooClient
from app.services.base import BaseService
from ..config import settings


class OdooService(BaseService):
    """
    Servicio que encapsula la lógica de negocio para interactuar con Odoo.
    Utiliza OdooClient para las llamadas reales a la API.
    """

    def __init__(self):
        super().__init__()
        self.is_simulation = settings.odoo_simulation_mode
        if not self.is_simulation:
            self.client = OdooClient()
        self.log.warning(
            "OdooService está operando en MODO SIMULACIÓN."
            if self.is_simulation
            else "OdooService está operando en MODO REAL."
        )

    @log_execution
    async def _find_or_create_partner(self, phone: str) -> int:
        """
        Busca un contacto (res.partner) por teléfono. Si no existe, lo crea.
        Devuelve el ID del partner.
        """
        if self.is_simulation:
            self.log.info(f"SIMULACIÓN: Buscando partner con teléfono {phone}.")
            # Simulamos que no lo encontramos para forzar la creación
            self.log.info("SIMULACIÓN: Partner no encontrado, creando uno nuevo.")
            return 999  # Devuelve un ID falso

        domain = [("phone", "=", phone)]
        fields = ["id", "name"]
        partners = await self.client.search_read("res.partner", domain, fields, limit=1)

        if partners:
            partner_id = partners[0]["id"]
            self.log.info(f"Partner encontrado con ID: {partner_id}")
            return partner_id

        self.log.info(f"Partner con teléfono {phone} no encontrado. Creando uno nuevo.")
        partner_vals = {
            "name": f"Cliente WhatsApp {phone}",
            "phone": phone,
        }
        partner_id = await self.client.create("res.partner", partner_vals)
        self.log.info(f"Nuevo partner creado con ID: {partner_id}")
        return partner_id

    @log_execution
    async def create_opportunity_for_assistance(
        self, customer_query: str, chat_summary: str, customer_phone: str
    ) -> Dict[str, Any]:
        """
        Crea una Oportunidad (crm.lead) y devuelve un número de ticket amigable.
        """
        partner_id = await self._find_or_create_partner(customer_phone)
        title = f"Asistencia WhatsApp: {customer_query[:50]}"
        description = (
            f"Consulta Original:\n{customer_query}\n\n"
            f"Resumen de Interacción:\n{chat_summary}"
        )

        if self.is_simulation:
            self.log.info(
                f"SIMULACIÓN: Creando oportunidad para partner ID {partner_id}."
            )
            return {"success": True, "ticket_reference": "Ticket #123"}

        lead_vals = {
            "name": title,
            "partner_id": partner_id,
            "description": description,
            "type": "opportunity",
        }
        lead_id = await self.client.create("crm.lead", lead_vals)
        self.log.info(f"Oportunidad creada con ID: {lead_id} para partner {partner_id}")

        ticket_reference = f"Ticket #{lead_id}"
        return {"success": True, "ticket_reference": ticket_reference}

    @log_execution
    async def create_quotation(
        self, products: list, customer_phone: str
    ) -> Dict[str, Any]:
        """
        Crea un borrador de Cotización (sale.order) y devuelve el nombre oficial (ej. SO001).
        """
        if not products:
            return {"success": False, "error": "No se proporcionaron productos."}

        partner_id = await self._find_or_create_partner(customer_phone)

        if self.is_simulation:
            self.log.info(
                f"SIMULACIÓN: Creando cotización para partner ID {partner_id} con {len(products)} productos."
            )
            return {
                "success": True,
                "quotation_name": "SO456",
                "quotation_url": f"http://odoo.test/web#id=456&model=sale.order",
            }

        order_lines = []
        for p in products:
            try:
                product_id_odoo = int(p["product_id"])
                order_lines.append(
                    (0, 0, {"product_id": product_id_odoo, "product_uom_qty": 1})
                )
            except (ValueError, KeyError):
                self.log.warning(f"Producto inválido o sin ID: {p}. Saltando línea.")
                continue

        if not order_lines:
            return {
                "success": False,
                "error": "Ningún producto válido para crear la cotización.",
            }

        quotation_vals = {
            "partner_id": partner_id,
            "order_line": order_lines,
        }

        quotation_id = await self.client.create("sale.order", quotation_vals)
        self.log.info(f"Borrador de cotización creado con ID: {quotation_id}")

        # Leemos el registro recién creado para obtener su nombre legible (ej. "SO001")
        quotation_data = await self.client.search_read(
            "sale.order", [("id", "=", quotation_id)], ["name"], limit=1
        )
        quotation_name = (
            quotation_data[0]["name"] if quotation_data else str(quotation_id)
        )

        quotation_url = (
            f"{self.client.url}/web#id={quotation_id}&view_type=form&model=sale.order"
        )

        return {
            "success": True,
            "quotation_name": quotation_name,
            "quotation_url": quotation_url,
        }
