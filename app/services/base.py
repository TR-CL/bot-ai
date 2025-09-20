import logging
from abc import ABC


class BaseService(ABC):
    """
    Clase base abstracta para todos los servicios de la aplicación.

    Su propósito principal es estandarizar comportamientos comunes,
    como la inicialización del logger. El nombre del logger se deriva
    automáticamente del nombre de la clase hija, asegurando consistencia
    en los logs (ej: 'app.services.odoo_service').
    """

    def __init__(self):
        # Deriva el nombre del logger del módulo y nombre de la clase hija
        class_name = self.__class__.__name__
        module_name = self.__class__.__module__
        logger_name = f"{module_name}.{class_name}"
        self.log = logging.getLogger(logger_name)
        self.log.info(f"Service '{class_name}' initialized.")
