import asyncio
import json
import re
import logging
from typing import Any, Dict, List, Optional, Tuple

import httpx
from app.llm.base import LLMClient
from ..config import settings
from ..utils.serializers import json_default, slim_parts
from ..decorators import log_execution


class OllamaClient(LLMClient):
    """
    Cliente para Ollama que gestiona la comunicación, el parsing de JSON,
    y la ejecución de tool-calls, tanto en modo nativo como en fallback.
    """

    _SLIMMABLE_TOOLS = {"search_parts_by_details", "search_parts_by_oem"}

    def __init__(self, host: Optional[str] = None, model: Optional[str] = None):
        self.host = host or settings.ollama_host
        self.model = model or settings.ollama_model
        self.tool_mode = settings.ollama_tool_mode
        self._max_concurrency = settings.llm_concurrency
        self._sem = asyncio.Semaphore(self._max_concurrency)
        timeout_s = settings.llm_request_timeout_seconds
        limits = httpx.Limits(
            max_keepalive_connections=self._max_concurrency,
            max_connections=self._max_concurrency,
        )
        self._http = httpx.AsyncClient(timeout=timeout_s, limits=limits)
        self.log = logging.getLogger("app.llm.ollama")

    async def _chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Método privado para realizar la llamada POST a la API de Ollama."""
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if tools and self.tool_mode == "native":
            payload["tools"] = tools

        self.log.debug({"event": "ollama.request", "msg_count": len(messages)})
        try:
            async with self._sem:
                r = await self._http.post(f"{self.host}/api/chat", json=payload)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as e:
            status_code = getattr(e, "response", None) and getattr(
                e.response, "status_code", None
            )
            self.log.error(
                {
                    "event": "ollama.http_error",
                    "error_type": type(e).__name__,
                    "detail": str(e),
                    "status_code": status_code,
                }
            )
            raise

    @staticmethod
    def _extract_json_candidates_from_text(text: str) -> List[Any]:
        """Extrae todos los posibles bloques JSON de una cadena de texto."""
        candidates = []

        json_block_pattern = r"```(?:json)?\s*({[\s\S]*?})\s*```"
        for match in re.finditer(json_block_pattern, text, re.IGNORECASE):
            try:
                candidates.append(json.loads(match.group(1)))
            except json.JSONDecodeError:
                continue
        if not candidates:
            json_object_pattern = r"\{[\s\S]*?\}"
            for match in re.finditer(json_object_pattern, text):
                try:
                    candidates.append(json.loads(match.group(0)))
                except json.JSONDecodeError:
                    continue
        return candidates

    async def extract_data_from_text(
        self, user_text: str, system_prompt: str
    ) -> Dict[str, Any]:
        """
        Llama al LLM con un prompt específico para forzar la extracción de datos a JSON.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ]

        try:
            resp = await self._chat(messages)
            content = (resp.get("message") or {}).get("content", "")

            if content:
                json_candidates = self._extract_json_candidates_from_text(content)
                if json_candidates and isinstance(json_candidates[0], dict):
                    self.log.info(
                        {
                            "event": "extract_data_from_text.success",
                            "result": json.dumps(json_candidates[0]),
                        }
                    )
                    return json_candidates[0]

            self.log.warning(
                {"event": "extract_data_from_text.failed", "response_content": content}
            )
            return {}

        except Exception as e:
            self.log.error(
                {"event": "extract_data_from_text.error", "error": str(e)},
                exc_info=True,
            )
            return {}

    def _extract_tool_calls_from_response(
        self, resp: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Extrae las llamadas a herramientas, ya sea de la estructura nativa o del texto."""
        native_calls = (resp.get("message") or {}).get("tool_calls")
        if isinstance(native_calls, list) and native_calls:
            self.log.info("Tool calls extracted from native structure.")
            return native_calls

        content = (resp.get("message") or {}).get("content", "")
        if content:
            json_candidates = self._extract_json_candidates_from_text(content)
            for data in json_candidates:
                if isinstance(data, dict) and isinstance(data.get("tool_calls"), list):
                    self.log.info("Tool calls extracted from JSON in content.")
                    return data["tool_calls"]

        self.log.info("No tool calls found in the response.")
        return []

    def _sanitize_tool_args(self, arguments: Optional[dict]) -> dict:
        """Limpia y normaliza los argumentos antes de pasarlos a las herramientas."""
        if not isinstance(arguments, dict):
            return {}
        clean: Dict[str, Any] = {}
        for k, v in arguments.items():
            if isinstance(v, str):
                v = v.strip()
                if v.lower() in {"", "nan", "null", "none"}:
                    v = None
            if k == "limit" and v is not None:
                try:
                    v = max(1, min(50, int(v)))
                except (ValueError, TypeError):
                    v = 8
            elif k == "vehicle_year" and v is not None:
                try:
                    v = int(v)
                except (ValueError, TypeError):
                    v = None
            clean[k] = v
        return clean

    async def _execute_tool_calls(
        self,
        tool_calls: List[Dict[str, Any]],
        tool_executor,
        messages: List[Dict[str, Any]],  # Pasamos el historial para contexto
    ) -> List[Dict[str, Any]]:
        """Ejecuta una lista de llamadas a herramientas en paralelo, con autocorrección."""

        async def _process_call(call: Dict[str, Any]) -> Dict[str, Any]:
            fn_data = call.get("function", {})
            name = fn_data.get("name")
            arguments = fn_data.get("arguments", {})

            if not name:
                name = call.get("name")
                arguments = call.get("parameters", call.get("arguments", {}))

            if not name:
                return {}

            clean_args = self._sanitize_tool_args(arguments)

            # --- RED DE SEGURIDAD ---
            # Si el LLM olvidó la descripción de la pieza, la inyectamos desde el último mensaje del usuario.
            if name == "search_parts_by_details" and not clean_args.get(
                "part_description"
            ):
                last_user_message = next(
                    (m["content"] for m in reversed(messages) if m["role"] == "user"),
                    None,
                )
                if last_user_message:
                    self.log.warning(
                        {
                            "event": "tool_call.patch",
                            "reason": "Missing part_description from LLM, injecting from last user message.",
                            "injected_value": last_user_message,
                        }
                    )
                    clean_args["part_description"] = last_user_message

            result = await tool_executor(name, clean_args)

            if name in self._SLIMMABLE_TOOLS:
                result = slim_parts(result)

            return {
                "tool_call_id": call.get("id"),
                "name": name,
                "arguments": clean_args,
                "result": result,
            }

        tasks = [_process_call(call) for call in tool_calls]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r]

    @staticmethod
    def _append_tool_results_to_messages(
        base_messages: List[Dict[str, Any]], tool_results: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Agrega los resultados de las herramientas al historial de mensajes."""
        msgs = list(base_messages)
        for tr in tool_results:
            msgs.append(
                {
                    "role": "tool",
                    "content": json.dumps(
                        tr["result"], ensure_ascii=False, default=json_default
                    ),
                }
            )
        return msgs

    @log_execution
    async def chat_with_tools(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        tool_executor,
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Orquesta el ciclo completo de chat con herramientas:
        1. Llama al LLM.
        2. Extrae y ejecuta las herramientas, aplicando la red de seguridad.
        3. Llama al LLM de nuevo con los resultados para obtener la respuesta final.
        """
        debug_steps: List[Dict[str, Any]] = []

        resp1 = await self._chat(messages, tools)
        debug_steps.append({"stage": "model_turn_1", "raw_response": resp1})

        tool_calls = self._extract_tool_calls_from_response(resp1)
        if not tool_calls:
            final_content = (resp1.get("message") or {}).get("content", "")
            return final_content, debug_steps

        tool_results = await self._execute_tool_calls(
            tool_calls, tool_executor, messages
        )
        debug_steps.append({"stage": "tool_execution", "results": tool_results})

        messages_with_results = self._append_tool_results_to_messages(
            messages + [resp1["message"]], tool_results
        )
        resp2 = await self._chat(messages_with_results, tools)
        debug_steps.append({"stage": "model_turn_2", "raw_response": resp2})

        final_content = (resp2.get("message") or {}).get("content", "")
        return final_content, debug_steps
