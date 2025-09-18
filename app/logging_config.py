import logging
from logging.config import dictConfig
from .config import settings
from .context import correlation_id_var, session_id_var


# Creamos un filtro personalizado para inyectar nuestros IDs de contexto.
class ContextFilter(logging.Filter):
    def filter(self, record):
        record.correlation_id = correlation_id_var.get()
        record.session_id = session_id_var.get()
        return True


# Actualizamos el formato para incluir los nuevos campos.
LOG_FORMAT = "%(asctime)s | %(levelname)s | [%(correlation_id)s] [%(session_id)s] | %(name)s | %(message)s"


def get_logging_config() -> dict:
    """
    Construye la configuración de logging dinámicamente
    basándose en las variables de entorno.
    """
    handlers = {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "level": "DEBUG",
            "filters": ["context_filter"],  # Aplicamos el filtro al handler
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "formatter": "default",
            "filename": settings.log_file_path,
            "maxBytes": 1024 * 1024 * 5,  # 5 MB
            "backupCount": 5,
            "level": "INFO",
            "filters": ["context_filter"],  # Y aquí también
        },
    }

    active_handler = "file" if settings.stage == "dev" else "console"

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {  # Definimos nuestro filtro
            "context_filter": {"()": ContextFilter}
        },
        "formatters": {
            "default": {"format": LOG_FORMAT},
        },
        "handlers": handlers,
        "root": {"level": "INFO", "handlers": [active_handler]},
        "loggers": {
            "app": {"level": "DEBUG", "handlers": [active_handler], "propagate": False},
            "app.llm": {
                "level": "DEBUG",
                "handlers": [active_handler],
                "propagate": False,
            },
            "app.tools": {
                "level": "DEBUG",
                "handlers": [active_handler],
                "propagate": False,
            },
            "app.services": {
                "level": "DEBUG",
                "handlers": [active_handler],
                "propagate": False,
            },
            "app.decorators": {
                "level": "DEBUG",
                "handlers": [active_handler],
                "propagate": False,
            },
        },
    }


def setup_logging():
    """Carga la configuración de logging."""
    config = get_logging_config()
    dictConfig(config)

    # El resto de la configuración de uvicorn permanece igual
    if settings.stage == "dev":
        logging.getLogger("uvicorn").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    else:
        logging.getLogger("uvicorn").setLevel(logging.INFO)
        logging.getLogger("uvicorn.error").setLevel(logging.INFO)
        logging.getLogger("uvicorn.access").setLevel(logging.INFO)
