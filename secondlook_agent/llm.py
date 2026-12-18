"""Model adapters. The loop talks to one small interface; each provider translates.

History format (provider-neutral), kept by loop.py:
  {"role": "user", "text": str}
  {"role": "assistant", "text": str, "tool_calls": [ToolCall...], "raw": provider-native message}
  {"role": "tool", "results": [{"id": str, "content": str, "is_error": bool}]}
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    input_tokens: int = 0
    output_tokens: int = 0
    raw: object = None


class MissingKey(RuntimeError):
    pass


def _key(env_name: str) -> str:
    v = os.environ.get(env_name)
    if not v:
        raise MissingKey(
            f"{env_name} is not set. Set it yourself in PowerShell (never paste keys into chat or files):\n"
            f'  setx {env_name} "<your key>"   then open a NEW terminal.'
        )
    return v


# ------------------------------------------------------------- Anthropic ---

class AnthropicLLM:
    def __init__(self, cfg: dict):
        import anthropic
        self.anthropic = anthropic
        self.cfg = cfg
        self.client = anthropic.Anthropic(api_key=_key(cfg["api_key_env"]), max_retries=2)

    def step(self, system: str, history: list[dict], tools: list[dict]) -> Reply:
        messages = []
        for h in history:
            if h["role"] == "user":
                messages.append({"role": "user", "content": h["text"]})
            elif h["role"] == "assistant":
                # Send back the exact content blocks (incl. thinking blocks) the API returned.
                messages.append({"role": "assistant", "content": h["raw"]})
            else:
                messages.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"], "is_error": r["is_error"]}
                    for r in h["results"]
                ]})
        resp = self.client.messages.create(
            model=self.cfg["model"],
            max_tokens=self.cfg.get("max_tokens", 16000),
            system=system,
            tools=[{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools],
            messages=messages,
            output_config={"effort": self.cfg.get("effort", "medium")},
        )
        raw = [b.model_dump(exclude_none=True) for b in resp.content]
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, b.input) for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason == "max_tokens":
            calls = []      # a tool call cut off mid-way is not safe to run
        u = resp.usage
        tokens_in = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) \
            + (getattr(u, "cache_read_input_tokens", 0) or 0)
        return Reply(text, calls, resp.stop_reason, tokens_in, u.output_tokens or 0, raw)


# -------------------------------------------------------------- DeepSeek ---

class DeepSeekLLM:
    """DeepSeek's API is OpenAI-compatible, so it uses the openai SDK with a different base_url."""

    def __init__(self, cfg: dict):
        from openai import OpenAI
        self.cfg = cfg
        self.client = OpenAI(api_key=_key(cfg["api_key_env"]), base_url=cfg["base_url"], max_retries=2)

    def step(self, system: str, history: list[dict], tools: list[dict]) -> Reply:
        messages = [{"role": "system", "content": system}]
        for h in history:
            if h["role"] == "user":
                messages.append({"role": "user", "content": h["text"]})
            elif h["role"] == "assistant":
                messages.append(h["raw"])
            else:
                for r in h["results"]:
                    content = ("ERROR: " if r["is_error"] else "") + r["content"]
                    messages.append({"role": "tool", "tool_call_id": r["id"], "content": content})
        resp = self.client.chat.completions.create(
            model=self.cfg["model"],
            max_tokens=self.cfg.get("max_tokens", 8000),
            messages=messages,
            tools=[{"type": "function", "function": t} for t in tools],
        )
        choice = resp.choices[0]
        msg = choice.message
        calls = []
        raw = {"role": "assistant", "content": msg.content or ""}
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:
            raw["reasoning_content"] = reasoning   # UNVERIFIED: some DeepSeek modes want this sent back
        if msg.tool_calls:
            raw["tool_calls"] = []
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"_invalid_json": tc.function.arguments}
                calls.append(ToolCall(tc.id, tc.function.name, args))
                raw["tool_calls"].append({"id": tc.id, "type": "function",
                                          "function": {"name": tc.function.name, "arguments": tc.function.arguments}})
        u = resp.usage
        return Reply(msg.content or "", calls, choice.finish_reason or "",
                     u.prompt_tokens if u else 0, u.completion_tokens if u else 0, raw)


# ------------------------------------------------------------------ Mock ---

class MockLLM:
    """A scripted fake model: returns pre-written tool calls in order. Costs $0.

    Use it to test the loop, tools and guardrails before spending money. It is not intelligent:
    it does not read the tool results.
    """

    def __init__(self, script: list[list[tuple[str, dict]]]):
        self.script = script
        self.i = 0

    def step(self, system: str, history: list[dict], tools: list[dict]) -> Reply:
        if self.i >= len(self.script):
            return Reply("(mock script finished)", [], "end_turn", raw=[{"type": "text", "text": "(done)"}])
        calls = [ToolCall(f"mock_{self.i}_{j}", n, a) for j, (n, a) in enumerate(self.script[self.i])]
        self.i += 1
        return Reply(f"(mock step {self.i})", calls, "tool_use", raw=[])


def make_llm(cfg: dict, provider: str, mock_script=None):
    if provider == "anthropic":
        return AnthropicLLM(cfg["anthropic"])
    if provider == "deepseek":
        return DeepSeekLLM(cfg["deepseek"])
    if provider == "mock":
        return MockLLM(mock_script)
    raise ValueError(f"Unknown provider '{provider}'")


def price(cfg: dict, provider: str) -> tuple[float, float]:
    if provider == "mock":
        return 0.0, 0.0
    p = cfg[provider]
    return p["usd_per_m_input"], p["usd_per_m_output"]
