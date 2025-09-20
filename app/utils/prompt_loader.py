import json
import logging
import os

log = logging.getLogger("app.prompts")

PROMPTS_DIR = "app/prompts"


def _read_file(filename: str, default: str = "") -> str:
    """Helper to read a file from the prompts directory."""
    path = os.path.join(PROMPTS_DIR, filename)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        log.warning("Prompt file not found: %s. Using default.", path)
        return default
    except Exception:
        log.exception("Failed to load prompt from %s", path)
        return default


def _read_json_file(filename: str, default: dict = {}) -> dict:
    """Helper to read and parse a JSON file."""
    content = _read_file(filename, default="{}")
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        log.exception("Failed to parse JSON from %s", filename)
        return default


def get_system_prompt() -> str:
    """Loads the main system prompt from a markdown file."""
    return _read_file("system.md", "Eres un asistente de ventas de repuestos.")


def get_fallback_prompt_template() -> str:
    """
    Carga la plantilla de prompt para el modo de tool-calling de fallback.
    Esta plantilla debe contener placeholders como {system_prompt} y {tools_json}.
    """
    default_template = (
        "{system_prompt}\n\n## Herramientas Disponibles\n"
        "Si necesitas usar una herramienta, responde con un bloque de código JSON que contenga "
        "una clave 'tool_calls' con una lista de las herramientas a ejecutar.\n"
        "Especificación de herramientas:\n{tools_json}"
    )
    return _read_file("fallback_template.md", default=default_template)


def get_data_extraction_prompt() -> str:
    """Loads the data extraction prompt from a markdown file."""
    return _read_file("data_extraction.md", "Extrae datos a un JSON.")


def get_planner_prompt() -> str:
    """
    Loads the system prompt for the Planner agent. This prompt instructs
    the LLM to decide the next action and return a structured JSON plan.
    """
    return _read_file(
        "planner_system.md",
        "Tu tarea es planificar la siguiente acción devolviendo un JSON.",
    )


def get_bot_responses() -> dict:
    """Loads structured bot responses from a JSON file."""
    return _read_json_file("bot_responses.json", {})
