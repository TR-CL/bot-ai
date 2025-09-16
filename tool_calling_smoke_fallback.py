from __future__ import annotations
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import typer
from pydantic import BaseModel, Field, ValidationError
import ollama

app = typer.Typer(add_completion=False)

# ==========================
# Herramientas de ejemplo
# ==========================


def get_time(fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    return datetime.now().strftime(fmt)


def add(a: int, b: int) -> int:
    return int(a) + int(b)


AVAILABLE_TOOLS: Dict[str, Callable[..., Any]] = {
    "get_time": get_time,
    "add": add,
}


# ==========================
# Modelos Pydantic (validación)
# ==========================
class FinalPayload(BaseModel):
    time: str
    sum: int


@dataclass
class ToolCall:
    name: str
    parameters: Dict[str, Any]


# ==========================
# Utilidades
# ==========================


def safe_json_loads(s: str) -> Optional[Any]:
    try:
        return json.loads(s)
    except Exception:
        return None


def extract_json_candidates(text: str) -> List[Any]:
    candidates: List[Any] = []
    for m in re.finditer(r"```json\s*(\{[\s\S]*?\})\s*```", text, re.IGNORECASE):
        obj = safe_json_loads(m.group(1))
        if obj is not None:
            candidates.append(obj)
    for m in re.finditer(r"\{[\s\S]*?\}", text):
        obj = safe_json_loads(m.group(0))
        if obj is not None:
            candidates.append(obj)
    return candidates


def parse_tool_calls_from_text(content: str) -> List[ToolCall]:
    for candidate in extract_json_candidates(content):
        if isinstance(candidate, dict) and isinstance(
            candidate.get("tool_calls"), list
        ):
            calls: List[ToolCall] = []
            for it in candidate["tool_calls"]:
                if not isinstance(it, dict):
                    continue
                name = it.get("name")
                params = it.get("parameters", {}) or {}
                if isinstance(name, str) and isinstance(params, dict):
                    calls.append(ToolCall(name=name, parameters=params))
            if calls:
                return calls
    return []


def coerce_parameters(fn: Callable[..., Any], params: Dict[str, Any]) -> Dict[str, Any]:
    """Intenta castear strings numéricos a int/float según necesita la función."""
    import inspect

    sig = inspect.signature(fn)
    coerced = {}
    for k, v in params.items():
        if k not in sig.parameters:
            coerced[k] = v
            continue
        annot = sig.parameters[k].annotation
        if annot in (int, float) and isinstance(v, str):
            try:
                coerced[k] = int(v) if annot is int else float(v)
                continue
            except ValueError:
                pass
        coerced[k] = v
    return coerced


def execute_tool_calls(calls: List[ToolCall]) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    for call in calls:
        fn = AVAILABLE_TOOLS.get(call.name)
        if not fn:
            results[call.name] = {"error": f"tool '{call.name}' not found"}
            continue
        try:
            params = coerce_parameters(fn, call.parameters)
            out = fn(**params)
        except TypeError:
            out = fn(**{k: v for k, v in call.parameters.items()})
        results[call.name] = out
    return results


def chat_with_retry(
    model: str,
    messages: List[Dict[str, str]],
    tools=None,
    max_retries: int = 3,
    backoff: float = 1.5,
    timeout_s: float = 120.0,
):
    start = time.time()
    attempt = 0
    last_exc = None
    while attempt < max_retries:
        try:
            # Nota: el SDK de ollama no expone timeout directo; puedes envolver con señales/hilos si necesitas hard-timeout.
            return (
                ollama.chat(model=model, messages=messages, tools=tools)
                if tools
                else ollama.chat(model=model, messages=messages)
            )
        except Exception as e:
            last_exc = e
            attempt += 1
            if time.time() - start > timeout_s:
                break
            sleep_for = backoff**attempt
            print(
                f"[retry] fallo intento {attempt}: {e}. Reintentando en {sleep_for:.1f}s..."
            )
            time.sleep(sleep_for)
    raise RuntimeError(f"ollama.chat falló tras {attempt} intentos: {last_exc}")


# ==========================
# Prompt por defecto
# ==========================
DEFAULT_USER_TASK = (
    "Necesito la hora actual en formato YYYY-MM-DD HH:MM y también calcula 7+5. "
    "Usa herramientas si lo crees necesario y devuelve un JSON final conciso."
)

FALLBACK_INSTRUCTION = (
    "Devuelve SOLO un JSON con este esquema exacto, sin texto adicional ni markdown: "
    '{"tool_calls": [ {"name": "get_time", "parameters": {"fmt": "%Y-%m-%d %H:%M"}}, '
    '{"name": "add", "parameters": {"a": 7, "b": 5}} ]}'
)


# ==========================
# Comando principal
# ==========================
@app.command()
def run(
    model: str = typer.Option("llama3.1:8b-instruct-q4_K_M", help="Modelo Ollama"),
    user_task: str = typer.Option(DEFAULT_USER_TASK, help="Instrucción del usuario"),
    use_fallback: bool = typer.Option(
        True, help="Intentar modo fallback si no hay tool_calls nativos"
    ),
    use_model_final: bool = typer.Option(
        False, help="Hacer segunda vuelta con el modelo para redactar JSON final"
    ),
):
    messages = [{"role": "user", "content": user_task}]

    print("=== Intento 1: tool-calling nativo ===")
    try:
        response = chat_with_retry(
            model=model, messages=messages, tools=[get_time, add]
        )
    except Exception as e:
        print(f"[error] Llamada con tools falló: {e}")
        if not use_fallback:
            raise
        response = None

    results: Dict[str, Any] = {}
    native_calls = getattr(response.message, "tool_calls", None) if response else None

    if native_calls:
        print("-- Ejecutando tool_calls nativos...")
        calls = [
            ToolCall(name=tc.function.name, parameters=tc.function.arguments or {})
            for tc in native_calls
        ]
        results = execute_tool_calls(calls)
    else:
        if not use_fallback:
            print("-- No hubo tool_calls nativos y fallback desactivado. Abortando.")
            sys.exit(2)
        print("-- Sin tool_calls nativos. Intento fallback...")
        messages_fb = messages + [{"role": "user", "content": FALLBACK_INSTRUCTION}]
        fb_resp = chat_with_retry(model=model, messages=messages_fb)
        print("-- Respuesta fallback (texto):\n", fb_resp.message.content)
        calls = parse_tool_calls_from_text(fb_resp.message.content or "")
        if not calls:
            print("-- No se pudieron extraer tool_calls del texto. Abortando.")
            sys.exit(3)
        print("-- Ejecutando tool_calls (fallback)...")
        results = execute_tool_calls(calls)

    print("\n=== Resultados de herramientas ===")
    print(json.dumps(results, ensure_ascii=False, indent=2))

    final_json = FinalPayload(
        time=str(results.get("get_time")), sum=int(results.get("add"))
    )
    print("\n=== JSON final (determinístico) ===")
    print(final_json.model_dump_json())

    if use_model_final:
        final_messages = messages + [
            response.message if response else {"role": "assistant", "content": ""},
            {"role": "tool", "content": json.dumps(results, ensure_ascii=False)},
            {
                "role": "user",
                "content": "Con estos resultados, devuelve SOLO un JSON final conciso con las claves: time y sum.",
            },
        ]
        final = chat_with_retry(model=model, messages=final_messages)
        print("\n=== Respuesta final (modelo) ===")
        print(final.message.content)


if __name__ == "__main__":
    app()
