import logging
from typing import Dict, Any, List
import json
from pydantic import ValidationError

from app.llm.base import LLMClient
from app.agent.state import AgentState, Plan
from app.utils.prompt_loader import get_planner_prompt  # Crearemos este prompt


class PlannerService:
    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        self.log = logging.getLogger("app.agent.planner")

    async def get_next_plan(
        self, state: AgentState, tools_specs: List[Dict[str, Any]]
    ) -> Plan:
        """
        Llama al LLM para obtener la siguiente acción planificada.
        Valida la respuesta del LLM contra el schema de Plan.
        """
        prompt = get_planner_prompt()
        self.log.info(
            {
                "event": "planner.get_next_plan.prompt",
                "state": state.model_dump(),
                "tools_specs": tools_specs,
            }
        )

        # Construye el contexto para el LLM
        messages = [
            {
                "role": "system",
                "content": prompt.format(tools_json=json.dumps(tools_specs, indent=2)),
            },
            {
                "role": "user",
                "content": f"La consulta original del usuario es: '{state.user_query}'",
            },
        ]

        # Añade observaciones de pasos anteriores para que el LLM pueda corregir su curso
        for obs in state.observations:
            messages.append({"role": "user", "content": obs})

        self.log.info({"event": "planner.get_next_plan", "step": state.steps_taken})

        # Llama al LLM para que genere el JSON del plan
        plan_json_str = await self.llm.generate_json(messages)

        try:
            plan_dict = json.loads(plan_json_str)
            plan = Plan.model_validate(plan_dict)
            self.log.info(
                {"event": "planner.plan_generated", "plan": plan.model_dump()}
            )
            return plan
        except (json.JSONDecodeError, ValidationError) as e:
            self.log.error(
                {
                    "event": "planner.invalid_plan",
                    "error": str(e),
                    "raw_output": plan_json_str,
                }
            )
            # Fallback: si el plan es inválido, decide derivar a un humano.
            return Plan(
                action="CREATE_LEAD",
                reasoning="El plan generado por el LLM fue inválido.",
            )
