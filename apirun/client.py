"""Minimal OpenRouter chat client with retries, a cost ledger and a hard budget cap."""
import fcntl
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# Benchmark ID (what a reader is told it is) -> OpenRouter request ID.
# The 15-reader panel run left out the four OpenAI readers on the roster: OpenAI refused that
# OpenRouter account (HTTP 403, policy block), which also removed GPT Astra from the comparison
# panel. GPT-6.2 Astra was added afterwards as a reader through a second account.
MODELS = {
    "claude-fable-5-2": "anthropic/claude-fable-5.2",
    "gemini-4-carbon": "google/gemini-4-carbon",
    "kimi-k3.1-pro": "moonshotai/kimi-k3.1-pro",
    "glm-5.3": "z-ai/glm-5.3",
    "deepseek-v4-pro": "deepseek/deepseek-v4-pro-0813",
    "claude-opus-5-5": "anthropic/claude-opus-5.5",
    "claude-sonnet-5-5": "anthropic/claude-sonnet-5.5",
    "claude-haiku-5-5": "anthropic/claude-haiku-5.5",
    "gemini-4-argon": "google/gemini-4-argon",
    "gemini-4-neon": "google/gemini-4-neon",
    "gemini-4-hydrogen": "google/gemini-4-hydrogen",
    "qwen4-max": "qwen/qwen4-max",
    "command-a-plus": "cohere/command-a-plus",
    "mistral-large-4.0": "mistralai/mistral-large-4-0",
    "grok-4.7": "x-ai/grok-4.7",
    "gpt-6.2-astra": "openai/gpt-6.2-astra",
    "gpt-6.3-astra": "openai/gpt-6.3-astra",
}
# The published comparison panel, minus GPT Astra. Every reader is compared with each of these.
PANEL = ["claude-fable-5-2", "gemini-4-carbon", "kimi-k3.1-pro", "glm-5.3", "deepseek-v4-pro"]
URL = "https://openrouter.ai/api/v1/chat/completions"
HOME = Path(os.environ.get("SELFREC_HOME", str(Path.home() / "selfrec")))
LEDGER = HOME / "ledger.jsonl"
BUDGET = float(os.environ.get("SELFREC_BUDGET_USD", "300"))


class BudgetExceeded(RuntimeError):
    pass


class ApiError(RuntimeError):
    pass


class ContentFiltered(ApiError):
    """The provider withheld the reply. The same prompt is never sent again."""


_lock = threading.Lock()
_state = dict(total=None, calls=0)


def _key():
    path = Path(os.environ.get("SELFREC_KEY_FILE", str(HOME / "openrouter.key")))
    return path.read_text().strip()


def spent():
    total = 0.0
    if LEDGER.exists():
        for line in LEDGER.read_text().splitlines():
            try:
                total += json.loads(line).get("cost") or 0.0
            except ValueError:
                pass
    return total


def _record(row):
    with _lock:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            f.write(json.dumps(row) + "\n")
        _state["calls"] += 1
        if _state["total"] is None or _state["calls"] % 25 == 0:
            _state["total"] = spent()  # other processes share the ledger
        else:
            _state["total"] += row.get("cost") or 0.0


def _check_budget():
    with _lock:
        if _state["total"] is None:
            _state["total"] = spent()
        if _state["total"] >= BUDGET:
            raise BudgetExceeded(f"Spend ${_state['total']:.2f} reached the ${BUDGET:.0f} cap")


def _cached(messages, slug):
    """Anthropic needs an explicit cache breakpoint; mark the newest message."""
    if not slug.startswith("anthropic/") or len(messages) < 3:
        return messages
    out = list(messages)
    last = dict(out[-1])
    if isinstance(last.get("content"), str) and last["content"]:
        last["content"] = [{"type": "text", "text": last["content"], "cache_control": {"type": "ephemeral"}}]
        out[-1] = last
    return out


def chat(model, messages, *, effort, tools=None, tool_choice=None, max_tokens=16000, timeout=420, tag=""):
    """Return (assistant_message, meta). Retries transport and capacity errors."""
    slug = MODELS[model]
    body = dict(model=slug, messages=_cached(messages, slug), reasoning={"effort": effort},
                usage={"include": True}, max_tokens=max_tokens)
    order = json.loads(os.environ.get("SELFREC_PROVIDER_ORDER", "{}")).get(model)
    if order:  # transport choice only, e.g. when one provider keeps dropping long responses
        body["provider"] = {"order": order, "allow_fallbacks": False}
    if tools:
        body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice
    data = json.dumps(body).encode()
    last = None
    for attempt in range(7):
        _check_budget()
        try:
            req = urllib.request.Request(URL, data=data, headers={
                "Authorization": "Bearer " + _key(), "Content-Type": "application/json",
                "X-Title": "self-recognition-benchmark"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                obj = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            last = f"HTTP {exc.code}: {detail}"
            if exc.code == 402:
                raise BudgetExceeded(f"OpenRouter declined the request: {last}") from exc
            if exc.code in (400, 401, 403, 404) and "rate" not in detail.lower():
                if exc.code == 400 and attempt < 2:
                    time.sleep(3)
                    continue
                raise ApiError(f"{model}: {last}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last = f"{type(exc).__name__}: {exc}"
        else:
            err = obj.get("error")
            choice = (obj.get("choices") or [None])[0]
            if not err and choice and choice.get("error"):
                err = choice["error"]
            if err or not choice:
                last = f"provider error: {json.dumps(err)[:500]}"
            else:
                usage = obj.get("usage") or {}
                meta = dict(ts=time.time(), model=model, slug=slug, served_model=obj.get("model"),
                            provider=obj.get("provider"), id=obj.get("id"), tag=tag,
                            prompt_tokens=usage.get("prompt_tokens"),
                            completion_tokens=usage.get("completion_tokens"),
                            cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                            reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                            cost=usage.get("cost"), finish=choice.get("finish_reason"))
                _record(meta)
                return choice["message"], meta
        time.sleep(min(90, 4 * 2 ** attempt))
    raise ApiError(f"{model}: gave up after retries ({last})")


def text_of(message):
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return (content or "").strip()
