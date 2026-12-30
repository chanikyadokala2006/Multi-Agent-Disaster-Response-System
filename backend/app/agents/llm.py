"""A small client for AI models, and the loop that lets an agent use tools.

It speaks the "chat completions" format, which Gemini, Groq, OpenRouter, OpenAI, LM Studio and Ollama
all accept, so the provider can be changed in the .env file without changing code.
"""
import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlsplit

import httpx

from app.config import settings

log = logging.getLogger(__name__)
MAX_TURNS = 4


class ModelDown(Exception):
    """The AI service cannot be used right now. The message is shown to the official."""

    def __init__(self, message: str, wait: float = 60, try_another: bool = True):
        super().__init__(message)
        self.wait, self.try_another = wait, try_another


class BadAnswer(Exception):
    """The model answered, but not in a form the program can use."""


class Pool:
    """Shares the work between models, because free plans limit each model separately.

    Background work leaves one call a minute on each model for the official's own questions.
    """

    def __init__(self, models: list[str], per_minute: int):
        self.per_minute, self.lock = max(1, per_minute), threading.Lock()
        self.calls: dict[str, deque] = {m: deque() for m in models}
        self.rest_until = dict.fromkeys(models, 0.0)

    def _wait_for(self, model: str, background: bool) -> float:
        """Seconds until this model may be called. The caller holds the lock."""
        now, calls = time.monotonic(), self.calls[model]
        while calls and now - calls[0] >= 60:
            calls.popleft()
        room = max(1, self.per_minute - 1) if background else self.per_minute
        full = 60 - (now - calls[-room]) if len(calls) >= room else 0.0
        return max(full, self.rest_until[model] - now, 0.0)

    def pick(self, background: bool, tried: list[str]) -> str:
        """The model that is free soonest. Equal ones share the work."""
        with self.lock:
            left = [m for m in self.calls if m not in tried]
            if not left:
                raise ModelDown("Every AI model has reached its free limit. The rules are in use until it resets.",
                                min(self._wait_for(m, background) for m in self.calls))
            return min(left, key=lambda m: (self._wait_for(m, background), len(self.calls[m])))

    def take(self, model: str, background: bool) -> None:
        """Wait for a turn, or give up if that would take too long."""
        give_up = time.monotonic() + (70 if background else 15)
        while True:
            with self.lock:
                wait = self._wait_for(model, background)
                if not wait:
                    self.calls[model].append(time.monotonic())
                    return
            if time.monotonic() + wait > give_up:
                raise ModelDown(f"The AI service is at its limit. Try again in {round(wait) + 1} seconds.", wait)
            time.sleep(min(wait, 1) + 0.01)

    def rest(self, model: str, seconds: float) -> None:
        with self.lock:
            self.rest_until[model] = time.monotonic() + seconds


POOL = Pool(settings.AI_MODELS, settings.AI_CALLS_PER_MINUTE)


def _seconds(text: str) -> float:
    try:
        return max(1.0, float(text))
    except ValueError:
        return 60.0


def _rescue(res: httpx.Response, tools: list[dict]) -> dict | None:
    """gpt-oss sometimes adds its own markers to a tool name ("answer<|channel|>commentary").

    Groq then refuses the call but sends it along, so a good answer can still be used. think() checks its contents.
    """
    try:
        call = json.loads(res.json()["error"]["failed_generation"])
        name, args = call["name"].split("<|")[0].strip(), call["arguments"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if name not in [t["function"]["name"] for t in tools]:
        return None
    return {"role": "assistant", "content": "", "tool_calls": [{
        "id": f"rescued_{time.monotonic_ns()}", "type": "function",
        "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}]}


def chat(messages: list[dict], tools: list[dict], choice: str, background: bool, model: str) -> dict:
    """One call to one model. Returns the parts of its message that must be sent back in the next call."""
    host = urlsplit(settings.AI_BASE_URL).hostname
    body = {"model": model, "messages": messages, "tools": tools, "tool_choice": choice}
    if settings.AI_EFFORT:
        body["reasoning_effort"] = settings.AI_EFFORT
    for attempt in (1, 2):
        POOL.take(model, background)
        try:
            res = httpx.post(settings.AI_BASE_URL.rstrip("/") + "/chat/completions", timeout=60, json=body,
                             headers={"Authorization": f"Bearer {settings.AI_API_KEY}"})
        except httpx.HTTPError as error:
            raise ModelDown(f"Could not reach the AI service at {host}.", try_another=False) from error
        wait = _seconds(res.headers.get("retry-after", ""))
        if res.status_code == 429 and wait <= 20 and attempt == 1 and background:
            POOL.rest(model, wait)  # only the limit per minute; take() waits for it
            continue
        break
    if res.status_code == 400 and (rescued := _rescue(res, tools)):
        return rescued
    if res.status_code != 200:
        log.warning("%s answered %s: %s", model, res.status_code, res.text[:500])
    if res.status_code == 400:
        raise BadAnswer(f"{host} refused the request (error 400)")
    if res.status_code in (401, 403):
        raise ModelDown(f"The AI service at {host} did not accept the key. Save a new one with the start file (see the README).", 300, try_another=False)
    if res.status_code == 404:
        raise ModelDown(f"The AI service at {host} does not know the model {model}. Check AI_MODEL in the .env file.", 3600)
    if res.status_code == 429:
        raise ModelDown(f"The AI service at {host} has reached its free limit. The rules are in use until it resets.", wait)
    if res.status_code != 200:
        raise ModelDown(f"The AI service at {host} answered with error {res.status_code}.")
    try:
        message = res.json()["choices"][0]["message"]
        # tool_calls go back untouched: Gemini puts a signature in them that it checks
        return {"role": "assistant", "content": message.get("content") or "",
                **({"tool_calls": message["tool_calls"]} if message.get("tool_calls") else {})}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        raise BadAnswer("The AI service sent an unreadable answer") from error


@dataclass
class Tool:
    name: str
    about: str
    run: Callable[..., object] | None = None   # None: this tool ends the work and carries the answer
    fields: dict = field(default_factory=dict)  # name -> JSON schema
    optional: tuple = ()

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.about, "parameters": {
            "type": "object", "properties": self.fields, "required": [f for f in self.fields if f not in self.optional]}}}


def _check(tool: Tool, args: object) -> dict:
    """Models sometimes send the wrong type. Keep known fields and refuse anything unusable."""
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    kinds = {"string": str, "integer": int, "boolean": bool}
    clean = {}
    for name, schema in tool.fields.items():
        if name not in args:
            if name in tool.optional:
                continue
            raise ValueError(f"{name} is missing")
        value, kind = args[name], kinds[schema["type"]]
        if kind is int and isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ValueError(f"{name} must be {schema['type']}")
        if "enum" in schema and value not in schema["enum"]:
            raise ValueError(f"{name} must be one of {', '.join(schema['enum'])}")
        clean[name] = value.strip()[:1000] if kind is str else value
    return clean


def think(role: str, task: str, tools: list[Tool], ask: Callable | None = None, background: bool = True) -> tuple[dict, list[str]]:
    """Give an agent its job. If a model has reached its limit, the work starts again on another one.

    Returns the final answer and the names of the tools the agent chose to use.
    """
    if ask:  # tests use a scripted model
        return _work(role, task, tools, ask)
    tried: list[str] = []
    while True:
        model = POOL.pick(background, tried)
        try:
            return _work(role, task, tools, lambda m, t, c: chat(m, t, c, background, model))
        except BadAnswer:  # one model's nonsense must not waste the review if another can do it
            tried.append(model)
            if len(tried) == len(settings.AI_MODELS):
                raise
        except ModelDown as error:
            if not error.try_another:
                raise
            POOL.rest(model, error.wait)
            tried.append(model)
            if len(tried) == len(settings.AI_MODELS):
                raise


def _work(role: str, task: str, tools: list[Tool], ask: Callable) -> tuple[dict, list[str]]:
    """The agent loop: the model picks tools, reads what they return, and stops by calling a tool without `run`."""
    messages = [{"role": "system", "content": role}, {"role": "user", "content": task}]
    known, used, refusals = {t.name: t for t in tools}, [], 0
    for turn in range(MAX_TURNS):
        last = turn == MAX_TURNS - 1
        offered = [t for t in tools if t.run is None] if last else tools
        try:
            reply = ask(messages, [t.schema() for t in offered], "required" if last else "auto")
        except BadAnswer:  # small models sometimes write a broken tool call; a second try usually works
            refusals += 1
            if refusals > 1:
                raise
            continue
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if not calls:
            messages.append({"role": "user", "content": "Use the tools. Finish by calling "
                             + " or ".join(t.name for t in tools if t.run is None) + "."})
        for call in calls:
            name = (call.get("function") or {}).get("name")
            tool = known.get(name)
            try:
                if tool is None:
                    raise ValueError(f"there is no tool called {name}")
                args = _check(tool, json.loads(call["function"].get("arguments") or "{}"))
                if tool.run is None:
                    return args, used
                result = tool.run(**args)
                used.append(tool.name)
            except (ValueError, TypeError) as error:
                result = {"error": str(error)}
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "name": str(name),
                             "content": json.dumps(result, default=str)})
    raise BadAnswer("The AI model did not finish its answer")
