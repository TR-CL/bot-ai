import logging
from logging.config import dictConfig
from .config import settings

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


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
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "formatter": "default",
            "filename": settings.log_file_path,
            "maxBytes": 1024 * 1024 * 5,  # 5 MB por archivo
            "backupCount": 5,  # Mantiene 5 archivos de respaldo
            "level": "INFO",  # En archivo, guardamos desde nivel INFO
        },
    }

    # Seleccionamos el handler a usar basado en la variable de entorno
    active_handler = "file" if settings.stage == "dev" else "console"

    return {
        "version": 1,
        "disable_existing_loggers": False,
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

    if settings.stage == "dev":
        logging.getLogger("uvicorn").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    else:
        logging.getLogger("uvicorn").setLevel(logging.INFO)
        logging.getLogger("uvicorn.error").setLevel(logging.INFO)
        logging.getLogger("uvicorn.access").setLevel(logging.INFO)
