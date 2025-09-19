import logging
import json
from typing import List, Dict, Any

from app.agent.state import AgentState, Plan
from app.agent.planner import PlannerService
from app.agent.executor import ToolExecutor
from app.utils.serializers import slim_parts


class AgentOrchestrator:
    def __init__(
        self,
        planner: PlannerService,
        executor: ToolExecutor,
        tools_specs: List[Dict[str, Any]],
    ):
        self.planner = planner
        self.executor = executor
        self.tools_specs = tools_specs
        self.log = logging.getLogger("app.agent.orchestrator")
        self.trace_log = logging.getLogger("app.agent.trace")

    def _create_observation(self, tool_name: str, result: Any) -> str:
        """
        Convierte el resultado crudo de una herramienta en una observación concisa
        en lenguaje natural para el LLM.
        """
        if isinstance(result, dict) and "error" in result:
            return f"Observación: La herramienta {tool_name} falló con el error: {result['error']}"

        if "search_parts" in tool_name:
            if not result:
                return f"Observación: La búsqueda de repuestos con la herramienta {tool_name} no devolvió resultados."

            slimmmed_results = slim_parts(result)
            return f"Observación: La búsqueda de repuestos devolvió {len(result)} resultados. Aquí están los más relevantes: {json.dumps(slimmmed_results)}"

        # Observación genérica para otras herramientas
        return f"Observación: La herramienta {tool_name} se ejecutó con éxito y devolvió: {json.dumps(str(result))}"

    async def run(self, state: AgentState) -> str:
        self.trace_log.info(f"--- AGENT START --- | Query: '{state.user_query}'")

        while state.steps_taken < state.max_steps:
            state.steps_taken += 1

            plan = await self.planner.get_next_plan(state, self.tools_specs)
            self.trace_log.info(
                f"STEP {state.steps_taken} | PLAN: {plan.action} | Tool: {plan.tool_name or 'N/A'} | Reasoning: {plan.reasoning}"
            )

            if plan.action in ["RESPOND_USER", "ASK_USER", "CREATE_LEAD"]:
                self.trace_log.info(
                    f"--- AGENT FINISH --- | Reason: {plan.action} | Final Message: {plan.message_to_user}"
                )
                return (
                    plan.message_to_user
                    or "No pude procesar tu solicitud, un ejecutivo te contactará."
                )

            if plan.action == "RUN_TOOL":
                tool_result = await self.executor.execute(plan)
                observation = self._create_observation(plan.tool_name, tool_result)
                state.observations.append(observation)

                # Truncamos la observación para no llenar el log
                obs_summary = (
                    observation if len(observation) < 250 else f"{observation[:250]}..."
                )
                self.trace_log.info(
                    f"STEP {state.steps_taken} | OBSERVATION: {obs_summary}"
                )
            else:
                self.log.warning(
                    {"event": "orchestrator.unknown_action", "plan": plan.model_dump()}
                )

        self.trace_log.warning(
            f"--- AGENT FINISH (MAX STEPS) --- | Query: '{state.user_query}'"
        )
        return "He realizado varios pasos pero aún no llego a una conclusión. Para ayudarte mejor, derivaré tu consulta a un ejecutivo."
