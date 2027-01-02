"""CoordinatorAgent: a LangGraph workflow that routes a task, runs specialists in parallel and merges."""
import logging
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.specialists import ALL_AGENTS, Agent
from app.services.geo import in_flood

log = logging.getLogger(__name__)

ROUTES = {"SOS_RESPONSE": ["RescueAgent", "MedicalAgent", "EvacuationAgent", "ResourceAgent"],
          "REDIRECT": ["MedicalAgent", "EvacuationAgent"],
          "DISASTER_ASSESSMENT": ["AssessmentAgent"],
          "REALLOCATION": ["ResourceAgent"],
          "RESTOCK": ["ResourceAgent"],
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
    def brief(state: dict, waiting: list[dict], requests: list[dict], messages: int = 0) -> list[dict]:
        """At most six short lines on what matters now, most pressing first. Each has a level and a text."""
        lines = []

        def say(level: str, text: str) -> None:
            lines.append({"level": level, "text": text})

        for d in state["disasters"]:
            if not d["confirmed"]:
                say("critical", f"The app found a {d['type'].lower()} by itself. Check it on the Disasters and roads page.")
            elif not d["area_known"]:
                say("high", f"Nobody has marked where the {d['type'].lower()} is, so the agents treat no place as dangerous yet.")
        plans = [w["content"] for w in waiting if w["kind"] == "SOS_RESPONSE"]
        moved = sum(w["kind"] == "REDIRECT" for w in waiting)
        if moved:
            say("critical", f"{moved} approved {'plan needs' if moved == 1 else 'plans need'} a new route or destination.")
        if plans:
            urgent = sum(p["priority"] == "CRITICAL" for p in plans)
            people = sum(r["people"] for r in requests if r["status"] in ("RECEIVED", "UNDER_REVIEW"))
            say("critical" if urgent else "high", f"{len(plans)} {'request waits' if len(plans) == 1 else 'requests wait'} for a "
                f"decision, covering {people} {'person' if people == 1 else 'people'}. {urgent or 'None'} "
                f"{'is' if urgent == 1 else 'are'} critical.")
        boats = [t for t in state["teams"] if t["has_boat"]]
        free, wanted = sum(t["status"] == "AVAILABLE" for t in boats), sum(p["needs_boat"] for p in plans)
        if wanted > free:
            busy = any(r["status"] == "DISPATCHED" for r in requests)
            say("high", f"{wanted} {'request needs' if wanted == 1 else 'requests need'} a boat and {free} of {len(boats)} "
                f"{'is' if free == 1 else 'are'} free. " + ("Mark finished rescues as resolved to free teams."
                                                          if busy and not free else "Decide the most urgent first."))
        unsafe = [p["name"] for p in state["hospitals"] + state["shelters"] if in_flood((p["lat"], p["lon"]), state["zones"])]
        if unsafe:
            say("high", f"In a danger zone and not used by the agents: {', '.join(unsafe[:5])}{f' and {len(unsafe) - 5} more' if len(unsafe) > 5 else ''}.")
        safe = [h for h in state["hospitals"] if h["name"] not in unsafe]
        if state["zones"] and not sum(h["icu_capacity"] for h in safe):
            say("high", "No ICU bed is free outside the danger zone.")
        if messages:
            say("high", f"{messages} public {'message' if messages == 1 else 'messages'} may be asking for help. See the Messages page.")
        soon = sum(len(w["content"]["orders"]) for w in waiting if w["kind"] == "RESTOCK")
        if soon:
            say("high", f"{soon} {'supply runs' if soon == 1 else 'supplies run'} out within a day.")
        order = {"critical": 0, "high": 1}
        return sorted(lines, key=lambda line: order[line["level"]])[:6]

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
