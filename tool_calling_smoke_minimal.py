"""
Versión MINIMAL enfocada en modelos sin tool-calls nativos (DeepSeek local vía Ollama).
- Omite por completo el "Intento 1".
- Solicita explícitamente un JSON canónico con `tool_calls`.
- Parsea ese JSON desde texto, ejecuta las tools y SIEMPRE imprime un JSON final determinístico.

Uso:
  python3 tool_calling_smoke_minimal.py --model "MFDoom/deepseek-r1-tool-calling:7b" \
      --fmt "%Y-%m-%d %H:%M" --a 7 --b 5

Requisitos: pip install ollama
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import ollama

# ==========================
# Tools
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
# Utilidades de parsing JSON desde texto del modelo
# ==========================


def _safe_json_loads(s: str) -> Optional[Any]:
    try:
        return json.loads(s)
    except Exception:
        return None


def _extract_json_candidates(text: str) -> List[Any]:
    candidates: List[Any] = []

    # ```json ... ```
    for m in re.finditer(r"```json\s*(\{[\s\S]*?\})\s*```", text, re.IGNORECASE):
        obj = _safe_json_loads(m.group(1))
        if obj is not None:
            candidates.append(obj)

    # Primer objeto {...}
    for m in re.finditer(r"\{[\s\S]*?\}", text):
        obj = _safe_json_loads(m.group(0))
        if obj is not None:
            candidates.append(obj)

    return candidates


@dataclass
class ToolCall:
    name: str
    parameters: Dict[str, Any]


def _parse_tool_calls_from_text(content: str) -> List[ToolCall]:
    for candidate in _extract_json_candidates(content):
        if isinstance(candidate, dict) and isinstance(
            candidate.get("tool_calls"), list
        ):
            out: List[ToolCall] = []
            for it in candidate["tool_calls"]:
                if not isinstance(it, dict):
                    continue
                name = it.get("name")
                params = it.get("parameters", {}) or {}
                if isinstance(name, str) and isinstance(params, dict):
                    out.append(ToolCall(name=name, parameters=params))
            if out:
                return out
    return []


def _execute_tool_calls(calls: List[ToolCall]) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    for call in calls:
        fn = AVAILABLE_TOOLS.get(call.name)
        if not fn:
            results[call.name] = {"error": f"tool '{call.name}' not found"}
            continue
        try:
            out = fn(**call.parameters)
        except TypeError:
            out = fn(**{k: v for k, v in call.parameters.items()})
        results[call.name] = out
    return results


# ==========================
# Main
# ==========================


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="MFDoom/deepseek-r1-tool-calling:7b")
    parser.add_argument("--fmt", default="%Y-%m-%d %H:%M")
    parser.add_argument("--a", type=int, default=7)
    parser.add_argument("--b", type=int, default=5)
    args = parser.parse_args()

    user_task = (
        "Necesito la hora actual en formato YYYY-MM-DD HH:MM y también calcula "
        f"{args.a}+{args.b}. Usa herramientas si lo crees necesario y devuelve un JSON final conciso."
    )

    # Pedimos explícitamente un JSON con tool_calls
    fallback_instruction = (
        "Devuelve SOLO un JSON con este esquema exacto, sin texto adicional ni markdown: "
        + json.dumps(
            {
                "tool_calls": [
                    {"name": "get_time", "parameters": {"fmt": args.fmt}},
                    {"name": "add", "parameters": {"a": args.a, "b": args.b}},
                ]
            },
            ensure_ascii=False,
        )
    )

    messages = [
        {"role": "user", "content": user_task},
        {"role": "user", "content": fallback_instruction},
    ]

    print("python3 -m tool_calling_smoke_minimal\n")

    resp = ollama.chat(model=args.model, messages=messages)
    print("-- Respuesta del modelo (texto):\n", resp.message.content)

    calls = _parse_tool_calls_from_text(resp.message.content or "")
    if not calls:
        print("-- No se pudieron extraer tool_calls del texto. Abortando.")
        return

    results = _execute_tool_calls(calls)

    print("\n=== Resultados de herramientas ===")
    print(json.dumps(results, ensure_ascii=False, indent=2))

    # JSON final determinístico
    final_json = {
        "time": str(results.get("get_time")),
        "sum": results.get("add"),
    }
    print("\n=== JSON final ===")
    print(json.dumps(final_json, ensure_ascii=False))


if __name__ == "__main__":
    main()
