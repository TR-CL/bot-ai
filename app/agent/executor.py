import asyncio
import logging
from typing import Any, Dict, List
import json

from app.agent.registry import ToolRegistry
from app.utils.serializers import json_default, slim_parts


class ToolExecutor:
    _SLIMMABLE_TOOLS = {"search_parts_by_details", "search_parts_by_oem"}

    def __init__(self, registry: ToolRegistry):
        self.registry = registry
        self.log = logging.getLogger("app.agent.executor")

    async def _execute_one(
        self, tool_call: Dict[str, Any], session_id: str
    ) -> Dict[str, Any]:
        """Ejecuta una única llamada a herramienta y formatea el resultado."""
        func_details = tool_call.get("function", {})
        tool_name = func_details.get("name")
        arguments = func_details.get("arguments", {})
        call_id = tool_call.get("id")

        if not tool_name or tool_name not in self.registry:
            error_msg = f"Herramienta '{tool_name}' no encontrada."
            self.log.error(error_msg)
            return {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": json.dumps({"error": error_msg}),
            }

        tool_function = self.registry[tool_name]
        self.log.info(
            {"event": "executor.executing", "tool": tool_name, "args": arguments}
        )

        try:
            result = await tool_function(
                tool_name=tool_name, arguments=arguments, session_id=session_id
            )

            content = ""
            if tool_name in self._SLIMMABLE_TOOLS:
                slimmed_results = slim_parts(result)
                if not slimmed_results:
                    content = (
                        "No se encontraron repuestos que coincidan con la búsqueda."
                    )
                else:
                    summary = f"Se encontraron {len(slimmed_results)} repuestos compatibles. Aquí están los detalles:"
                    results_json = json.dumps(slimmed_results, default=json_default)
                    content = f"{summary}\n{results_json}"
            else:
                # Para otras herramientas, el comportamiento no cambia.
                content = json.dumps(result, default=json_default)

            return {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": content,
            }
        except Exception as e:
            self.log.exception({"event": "executor.error", "tool": tool_name})
            return {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": json.dumps({"error": str(e)}),
            }

    async def execute_calls(
        self, tool_calls: List[Dict[str, Any]], session_id: str
    ) -> List[Dict[str, Any]]:
        """Ejecuta una lista de llamadas a herramientas en paralelo."""
        tasks = [self._execute_one(call, session_id) for call in tool_calls]
        results = await asyncio.gather(*tasks)
        return results
