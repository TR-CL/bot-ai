import json
from typing import Any, Dict, List, Optional, Tuple
import httpx
import logging
from datetime import datetime, date
from app.llm.base import LLMClient
from bson import ObjectId
from ..config import settings
from ..utils.serializers import json_default, slim_parts


class OllamaClient(LLMClient):
    def __init__(self, host: str | None = None, model: str | None = None):
        self.host = host or settings.ollama_host
        self.model = model or settings.ollama_model
        self._http = httpx.AsyncClient(timeout=settings.llm_request_timeout_seconds)
        self.log = logging.getLogger("app.llm.ollama")

    # ---------- sanitización de args ----------
    @staticmethod
    def _coerce_int(v):
        if v in (None, ""):
            return None
        try:
            return int(v)
        except Exception:
            return None

    def _sanitize_tool_args(self, arguments: dict) -> dict:
        clean = {}
        for k, v in (arguments or {}).items():
            if v == "":
                v = None
            if k in {"limit", "vehicle_year"}:
                v = self._coerce_int(v)
            clean[k] = v
        return clean

    # ---------- chat base ----------
    async def _chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        self.log.debug(
            {
                "event": "ollama.request",
                "url": f"{self.host}/api/chat",
                "has_tools": bool(tools),
            }
        )
        r = await self._http.post(f"{self.host}/api/chat", json=payload)
        r.raise_for_status()
        data = r.json()
        self.log.debug({"event": "ollama.response", "keys": list(data.keys())})
        return data

    @staticmethod
    def _extract_tool_calls(resp: Dict[str, Any]) -> List[Dict[str, Any]]:
        # Estilo Ollama nativo
        tc = resp.get("message", {}).get("tool_calls")
        if tc:
            return tc
        # Fallback: algunos modelos devuelven texto con JSON
        try:
            content = resp.get("message", {}).get("content") or resp.get(
                "choices", [{}]
            )[0].get("message", {}).get("content", "")
            if content:
                data = json.loads(content)
                if isinstance(data, dict) and isinstance(data.get("tool_calls"), list):
                    return data["tool_calls"]
        except Exception:
            pass
        return []

    # ---------- JSON default para tool->assistant ----------
    @staticmethod
    def _json_default(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        if ObjectId and isinstance(o, ObjectId):
            return str(o)
        return str(o)

    # ---------- orquestación con tools ----------
    async def chat_with_tools(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]], tool_executor
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """
        1) Llama al LLM con tools
        2) Si hay tool_calls, ejecuta y arma segundo turno
        3) Devuelve (assistant_content, debug_steps)
        """
        debug: List[Dict[str, Any]] = []

        # Primer turno
        self.log.info("llm.chat start (turn=1)")
        resp1 = await self._chat(messages, tools)
        debug.append({"stage": "model_first", "raw": resp1})
        tool_calls = self._extract_tool_calls(resp1)
        self.log.info({"event": "tool_calls.detected", "count": len(tool_calls)})

        if not tool_calls:
            content = resp1.get("message", {}).get("content") or resp1.get(
                "choices", [{}]
            )[0].get("message", {}).get("content", "")
            return content, debug

        # Ejecutar tools
        tool_results = []
        for call in tool_calls:
            fn = call.get("function", {})
            name = fn.get("name")
            arguments = fn.get("arguments")
            self.log.debug({"event": "tool_call", "name": name, "arguments": arguments})

            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except Exception:
                    arguments = {}

            clean_args = self._sanitize_tool_args(arguments or {})
            result = await tool_executor(name, clean_args)

            if name == "search_parts":
                result = slim_parts(result)

            tool_results.append(
                {
                    "tool_call_id": call.get("id"),
                    "name": name,
                    "arguments": clean_args,
                    "result": result,
                }
            )
            self.log.debug(
                {
                    "event": "tool_result",
                    "name": name,
                    "size": len(result) if hasattr(result, "__len__") else "n/a",
                }
            )

        debug.append({"stage": "tools_executed", "results": tool_results})

        # Segundo turno: role=tool
        messages2 = list(messages)
        for tr in tool_results:
            messages2.append(
                {
                    "role": "tool",
                    "name": tr["name"],
                    "content": json.dumps(
                        tr["result"], ensure_ascii=False, default=json_default
                    ),
                }
            )

        self.log.info("llm.chat start (turn=2)")
        resp2 = await self._chat(messages2, tools)
        debug.append({"stage": "model_second", "raw": resp2})
        content = resp2.get("message", {}).get("content") or resp2.get("choices", [{}])[
            0
        ].get("message", {}).get("content", "")
        return content, debug
