import json
import re
import logging
from typing import Any, Dict, List, Tuple
import httpx
from ..config import settings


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

        # Modo Nativo: La API devuelve una estructura 'tool_calls'
        if message.get("tool_calls"):
            self.log.info("Native tool calls detected.")
            return message["tool_calls"]

        # Modo Fallback: El modelo escribe un bloque de código JSON en su respuesta de texto
        content = message.get("content", "")
        try:
            # Patrón para encontrar ```json [...] ```
            match = re.search(r"```json\s*([\s\S]*?)\s*```", content)
            if match:
                json_str = match.group(1)
                data = json.loads(json_str)
                # El JSON debe contener la clave 'tool_calls'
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

        # Adaptar la llamada según el modo de tool-calling
        if self.tool_mode == "native":
            payload["tools"] = tools
        else:  # Modo Fallback
            system_prompt = messages[0].get("content", "")
            tools_spec_str = json.dumps(tools, indent=2)
            prompt_with_tools = (
                f"{system_prompt}\n\n## Herramientas Disponibles\n"
                "Si necesitas usar una herramienta, responde con un bloque de código JSON que contenga "
                "una clave 'tool_calls' con una lista de las herramientas a ejecutar.\n"
                f"Especificación de herramientas:\n{tools_spec_str}"
            )
            # Modificamos el mensaje del sistema para esta llamada
            messages[0]["content"] = prompt_with_tools

        self.log.debug({"event": "ollama.request", "msg_count": len(messages)})

        try:
            r = await self._http.post(f"{self.host}/api/chat", json=payload)
            r.raise_for_status()
            response_data = r.json()

            # Extraer la respuesta de texto y las herramientas planificadas
            content = response_data.get("message", {}).get("content", "")
            tool_calls = self._extract_tool_calls(response_data)

            return content, tool_calls

        except httpx.HTTPError as e:
            self.log.error(f"Ollama HTTP error: {e}", exc_info=True)
            return (
                "Hubo un error de comunicación con el asistente. Por favor, intenta más tarde.",
                [],
            )
        except Exception as e:
            self.log.error(f"Unexpected error in Ollama client: {e}", exc_info=True)
            return "Ocurrió un error inesperado. El problema ha sido registrado.", []
