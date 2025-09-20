import json
import re
import logging
from typing import Any, Dict, List, Tuple
import httpx
from ..config import settings
from ..utils.prompt_loader import get_fallback_prompt_template


class OllamaClient:
    def __init__(self):
        self.host = settings.ollama_host
        self.model = settings.ollama_model
        self.tool_mode = settings.ollama_tool_mode
        self._http = httpx.AsyncClient(timeout=settings.llm_request_timeout_seconds)
        self.log = logging.getLogger("app.llm.ollama")

    def _extract_tool_calls(
        self, response_json: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Extrae tool_calls tanto en modo nativo como fallback."""
        message = response_json.get("message", {})

        if message.get("tool_calls"):
            self.log.info("Native tool calls detected.")
            return message["tool_calls"]

        content = message.get("content", "")
        try:
            match = re.search(r"```json\s*([\s\S]*?)\s*```", content)
            if match:
                json_str = match.group(1)
                data = json.loads(json_str)
                if isinstance(data, dict) and "tool_calls" in data:
                    self.log.info("Fallback tool calls extracted from JSON block.")
                    return data["tool_calls"]
        except (json.JSONDecodeError, TypeError):
            self.log.warning(
                "Could not parse JSON from fallback content.", exc_info=True
            )

        return []

    async def chat_and_plan(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Realiza una única llamada al LLM. Devuelve tanto la respuesta en texto
        (para el usuario) como las llamadas a herramientas planificadas (para el agente).
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }

        if self.tool_mode == "native":
            payload["tools"] = tools
        else:  # Modo Fallback
            system_prompt = messages[0].get("content", "")
            tools_spec_str = json.dumps(tools, indent=2)
            fallback_template = get_fallback_prompt_template()
            prompt_with_tools = fallback_template.format(
                system_prompt=system_prompt, tools_json=tools_spec_str
            )
            messages[0]["content"] = prompt_with_tools

        self.log.debug(
            {
                "event": "ollama.request_payload",
                "payload": json.dumps(payload, ensure_ascii=False, indent=2),
            }
        )

        try:
            r = await self._http.post(f"{self.host}/api/chat", json=payload)
            r.raise_for_status()
            response_data = r.json()

            self.log.debug(
                {
                    "event": "ollama.response_payload",
                    "response": json.dumps(response_data, ensure_ascii=False, indent=2),
                }
            )

            content = response_data.get("message", {}).get("content", "")
            tool_calls = self._extract_tool_calls(response_data)

            return content, tool_calls

        except httpx.HTTPStatusError as e:
            error_body = e.response.text
            self.log.error(
                {
                    "event": "ollama.http_status_error",
                    "status_code": e.response.status_code,
                    "error_body": error_body,
                },
                exc_info=True,
            )
            return (
                "Hubo un error de comunicación con el asistente. Por favor, intenta más tarde.",
                [],
            )
        except Exception as e:
            self.log.error(f"Unexpected error in Ollama client: {e}", exc_info=True)
            return "Ocurrió un error inesperado. El problema ha sido registrado.", []
