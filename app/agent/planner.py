import logging
from typing import Dict, Any, List
import json
from pydantic import ValidationError

from app.llm.base import LLMClient
from app.agent.state import AgentState, Plan
from app.utils.prompt_loader import get_planner_prompt


class PlannerService:
    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        self.log = logging.getLogger("app.agent.planner")

    async def get_next_plan(
        self, state: AgentState, tools_specs: List[Dict[str, Any]]
    ) -> Plan:
        """
        Llama al LLM para obtener la siguiente acción planificada.
        Ahora, el prompt se alimenta con los datos ya extraídos.
        """
        prompt_template = get_planner_prompt()

        # Creamos un contexto limpio para el Planner con los datos ya estructurados.
        context_for_planner = {
            "user_query": state.user_query,
            "extracted_data": state.extracted_data,
            "observations": state.observations,
        }
        context_str = json.dumps(context_for_planner, indent=2, ensure_ascii=False)

        prompt = prompt_template.format(
            tools_json=json.dumps(tools_specs, indent=2), current_state_json=context_str
        )

        messages = [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": "Basado en el estado actual, genera el siguiente plan de acción en formato JSON.",
            },
        ]

        self.log.info(
            {
                "event": "planner.get_next_plan",
                "step": state.steps_taken,
                "context": context_for_planner,
            }
        )

        plan_json_str = await self.llm.generate_json(messages)

        try:
            plan_dict = json.loads(plan_json_str)
            if plan_dict.get("action") == "RUN_TOOL" and not plan_dict.get(
                "parameters"
            ):
                if state.extracted_data:
                    self.log.info(
                        "Planner no especificó parámetros, usando extracted_data como fallback."
                    )
                    plan_dict["parameters"] = state.extracted_data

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
            return Plan(
                action="CREATE_LEAD",
                reasoning="El plan generado por el LLM fue inválido o no se pudo procesar.",
                parameters={
                    "customer_query": state.user_query,
                    "chat_summary": f"Error interno del agente: {e}",
                },
            )
