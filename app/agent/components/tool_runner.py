import asyncio
import json
import logging
import time
from typing import List

from app.agent.registry import ToolRegistry
from app.schemas.agent import ExecutionReport, Plan, ToolCall, ToolResult
from app.utils.serializers import json_default, slim_parts


class ToolRunner:
    """
    Componente que recibe un Plan y ejecuta las herramientas especificadas en él.
    Es una versión refactorizada y más robusta del antiguo ToolExecutor.
    """

    _SLIMMABLE_TOOLS = {"search_parts_by_details", "search_parts_by_oem"}

    def __init__(self, registry: ToolRegistry):
        """
        Inicializa el ToolRunner.

        Args:
            registry: Un diccionario que mapea nombres de herramientas a sus funciones ejecutables.
        """
        self.registry = registry
        self.log = logging.getLogger("app.agent.tool_runner")

    async def _execute_one(self, tool_call: ToolCall, session_id: str) -> ToolResult:
        """
        Ejecuta una única llamada a herramienta de forma segura, midiendo el tiempo
        y capturando errores.
        """
        start_time = time.perf_counter()

        if tool_call.name not in self.registry:
            error_msg = f"Herramienta '{tool_call.name}' no encontrada en el registro."
            self.log.error(error_msg)
            return ToolResult(
                tool_name=tool_call.name, success=False, output="", error=error_msg
            )

        tool_function = self.registry[tool_call.name]
        self.log.info(
            {
                "event": "tool_runner.executing",
                "tool": tool_call.name,
                "args": tool_call.arguments,
            }
        )

        try:
            # El dispatch de cada ToolInterface espera `tool_name` y `arguments`.
            result = await tool_function(
                tool_name=tool_call.name,
                arguments=tool_call.arguments,
                session_id=session_id,
            )

            # Lógica para "adelgazar" (slim) los resultados de ciertas herramientas
            if tool_call.name in self._SLIMMABLE_TOOLS:
                slimmed_results = slim_parts(result)
                if not slimmed_results:
                    content = (
                        "No se encontraron repuestos que coincidan con la búsqueda."
                    )
                else:
                    summary = f"Se encontraron {len(result)} repuestos compatibles."
                    results_json = json.dumps(slimmed_results, default=json_default)
                    content = f"{summary}\n{results_json}"
            else:
                content = json.dumps(result, default=json_default)

            latency_ms = int((time.perf_counter() - start_time) * 1000)
            self.log.info(
                f"Herramienta '{tool_call.name}' ejecutada con éxito en {latency_ms}ms."
            )

            return ToolResult(tool_name=tool_call.name, success=True, output=content)

        except Exception as e:
            self.log.exception({"event": "tool_runner.error", "tool": tool_call.name})
            return ToolResult(
                tool_name=tool_call.name, success=False, output="", error=str(e)
            )

    async def execute_plan(self, plan: Plan, session_id: str) -> ExecutionReport:
        """
        Ejecuta todas las `ToolCall` de un `Plan` en paralelo.

        Args:
            plan: El plan de ejecución generado por el Planner.
            session_id: El ID de la sesión actual.

        Returns:
            Un ExecutionReport con los resultados de todas las ejecuciones.
        """
        if not plan.tool_calls:
            self.log.info("El plan no tiene herramientas para ejecutar.")
            return ExecutionReport(results=[])

        tasks = [self._execute_one(call, session_id) for call in plan.tool_calls]

        # `gather` ejecuta las tareas concurrentemente. `return_exceptions=False`
        # significa que si una tarea falla, no detendrá a las demás.
        results: List[ToolResult] = await asyncio.gather(
            *tasks, return_exceptions=False
        )

        return ExecutionReport(results=results)
