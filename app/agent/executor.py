import logging
from typing import Any, Dict

from app.agent.registry import ToolRegistry
from app.agent.state import Plan


class ToolExecutor:
    def __init__(self, registry: ToolRegistry):  # Su única dependencia es el registro
        self.registry = registry
        self.log = logging.getLogger("app.agent.executor")

    async def execute(self, plan: Plan) -> Dict[str, Any]:
        tool_name = plan.tool_name
        if not tool_name or tool_name not in self.registry:
            error_msg = f"Herramienta '{tool_name}' no encontrada en el registro."
            self.log.error({"event": "executor.tool_not_found", "tool_name": tool_name})
            return {"error": error_msg}

        tool_function = self.registry[tool_name]

        self.log.info(
            {
                "event": "executor.executing_tool",
                "tool_name": tool_name,
                "params": plan.parameters,
            }
        )

        try:
            result = await tool_function(name=tool_name, arguments=plan.parameters)
            self.log.info({"event": "executor.tool_success", "tool_name": tool_name})
            return result
        except Exception as e:
            self.log.exception({"event": "executor.tool_error", "tool_name": tool_name})
            return {"error": f"Error al ejecutar la herramienta '{tool_name}': {e}"}
