import json
import re
import logging
from typing import Any, Dict, List, Tuple
import httpx
from ..config import settings
from ..utils.prompt_loader import get_fallback_prompt_template
from ..decorators import retry_on_exception


class OllamaClient:
    def __init__(self):
        self.host = settings.ollama_host
        self.model = settings.ollama_model
        self.vision_model = settings.ollama_vision_model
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

    @retry_on_exception(
        max_retries=2, delay=2, exception_to_catch=httpx.TimeoutException
    )
    async def analyze_image(self, image_b64: str, user_prompt: str) -> str:
        """
        NUEVO: Llama al modelo de visión (LVLM) para analizar una imagen.
        Devuelve una descripción en texto.
        """
        prompt_text = (
            "Eres un experto identificando repuestos de autos. Analiza la imagen."
            "Responde ÚNICAMENTE con el nombre del repuesto, por ejemplo: 'bujía', 'filtro de aire',"
            "NO añadas frases introductorias como 'la imagen muestra' o 'el repuesto es'. Sé directo."
            f"Contexto del usuario: '{user_prompt}'"
        )

        payload = {
            "model": self.vision_model,
            "messages": [
                {"role": "user", "content": prompt_text, "images": [image_b64]}
            ],
            "stream": False,
            "options": {"temperature": 0.1},
        }

        self.log.debug({"event": "ollama.vision_request", "model": self.vision_model})

        try:
            r = await self._http.post(f"{self.host}/api/chat", json=payload)
            r.raise_for_status()
            response_data = r.json()

            content = response_data.get("message", {}).get("content", "")
            self.log.info(
                {"event": "ollama.vision_response", "content_snippet": content[:100]}
            )
            return content

        except httpx.HTTPStatusError as e:
            self.log.error(f"Ollama vision API error: {e.response.text}", exc_info=True)
            return "Error: No se pudo analizar la imagen."
        except Exception as e:
            self.log.error(
                f"Unexpected error in Ollama vision client: {e}", exc_info=True
            )
            raise

    @retry_on_exception(
        max_retries=2, delay=2, exception_to_catch=httpx.TimeoutException
    )
    async def chat_and_plan(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Realiza una única llamada al LLM de texto. Devuelve tanto la respuesta en texto
        como las llamadas a herramientas planificadas.
        (El parámetro 'images' se ha movido al método específico 'analyze_image')
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }

        if self.tool_mode == "native":
            payload["tools"] = tools
        else:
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
                "payload_snippet": json.dumps(payload, ensure_ascii=False, indent=2)[
                    :500
                ],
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
        except httpx.TimeoutException as e:
            self.log.error(f"Ollama request timed out: {e}", exc_info=True)
            raise
        except Exception as e:
            self.log.error(f"Unexpected error in Ollama client: {e}", exc_info=True)
            return "Ocurrió un error inesperado. El problema ha sido registrado.", []
