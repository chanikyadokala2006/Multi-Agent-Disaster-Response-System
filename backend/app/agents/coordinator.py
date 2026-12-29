"""CoordinatorAgent: a LangGraph workflow that routes a task, runs specialists in parallel and merges."""
import logging
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.specialists import ALL_AGENTS, Agent

log = logging.getLogger(__name__)

ROUTES = {"SOS_RESPONSE": ["RescueAgent", "MedicalAgent", "EvacuationAgent", "ResourceAgent"],
          "REDIRECT": ["MedicalAgent", "EvacuationAgent"],
          "DISASTER_ASSESSMENT": ["AssessmentAgent"],
          "REALLOCATION": ["ResourceAgent"],
          "NEWS_CHECK": ["NewsAgent"]}


class SharedState(TypedDict, total=False):
    task: str
    data: dict  # snapshot of the database, the "shared situational view"
    findings: Annotated[dict, lambda a, b: {**a, **b}]
    result: dict


class CoordinatorAgent:
    def __init__(self, agents: list[Agent] | None = None):
        self.agents = {a.name: a for a in (agents or [cls() for cls in ALL_AGENTS])}
        graph = StateGraph(SharedState)
        for name in self.agents:
            graph.add_node(name, self._node(name))
            graph.add_edge(name, "merge")
        graph.add_node("merge", self._merge)
        graph.add_conditional_edges(START, self.route_task, list(self.agents))
        graph.add_edge("merge", END)
        self.graph = graph.compile()

    def route_task(self, state: SharedState) -> list[str]:
        return ROUTES[state["task"]]

    def orchestrate(self, task: str, data: dict) -> dict:
        out = self.graph.invoke({"task": task, "data": data, "findings": {}})
        return {**out["result"], "findings": out["findings"]}

    def _node(self, name: str):
        def run(state: SharedState) -> dict:
            try:
                finding = self.agents[name].process(state["data"])
            except Exception:  # one failed agent must not lose the request (NFR-03)
                log.exception("%s failed", name)
                finding = {"failed": True, "gaps": [f"{name} failed, check this part by hand"]}
            return {"findings": {name: finding}}
        return run

    @staticmethod
    def _merge(state: SharedState) -> dict:
        found = state["findings"]
        gaps = [g for name in ROUTES[state["task"]] for g in found[name]["gaps"]]
        if state["task"] != "SOS_RESPONSE":
            return {"result": {"gaps": gaps}}
        rescue, medical, evac, resource = (found[n] for n in ROUTES["SOS_RESPONSE"])
        return {"result": {
            "priority": rescue.get("level", state["data"]["sos"]["severity"]), "score": rescue.get("score", 0),
            "score_parts": rescue.get("score_parts", {}), "needs_boat": rescue.get("needs_boat", False),
            "team": rescue.get("team"), "hospital": medical.get("hospital"),
            "ambulance_from": medical.get("ambulance_from"), "hospital_route": medical.get("route"),
            "shelter": evac.get("shelter"), "shelter_people": evac.get("people", 0),
            "shelter_route": evac.get("route"), "kit_from": resource.get("kit_from"),
            "shortages": resource.get("shortages", []), "gaps": gaps}}
