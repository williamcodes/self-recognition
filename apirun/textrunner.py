"""API stand-in for tracks.shared.subscription.SubscriptionRunner (same ask() contract)."""
import fcntl
import hashlib
import json
import os
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from tracks.shared.subscription import Turn
from .client import ApiError, ContentFiltered, chat, text_of

BACKEND = "openrouter"
EFFORT = "low"  # the subscription runner pins low reasoning effort for these tracks


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


@contextmanager
def _lock(path):
    with path.open("a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def _save(path, data):
    with tempfile.NamedTemporaryFile("w", delete=False, dir=path.parent) as temp:
        json.dump(data, temp, ensure_ascii=False)
        temp.write("\n")
    os.replace(temp.name, path)


class ApiRunner:
    """Each new session is an independent message history; resumed sessions append to theirs."""

    def __init__(self, log_dir, workers=8, timeout=240, offline=False):
        self.logs = Path(log_dir).resolve()
        (self.logs / "sessions").mkdir(mode=0o700, parents=True, exist_ok=True)
        self.slots = threading.BoundedSemaphore(workers)
        self.timeout = timeout
        self.offline = offline

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def ask(self, model, prompt, *, cwd=None, session=None, key):
        if session and (session["model"] != model or session["backend"] != BACKEND):
            raise ValueError("A resumed session must use its original model and backend")
        base = self.logs / _digest(str(key))
        fingerprint = _digest([model, prompt, session, key])
        with _lock(base.with_suffix(".lock")):
            receipt = base.with_suffix(".json")
            if receipt.exists():
                data = json.loads(receipt.read_text())
                if data["fingerprint"] != fingerprint:
                    raise ValueError(f"Receipt key already used for a different request: {key}")
                return Turn(**data["turn"])
            if self.offline:
                raise RuntimeError(f"Offline replay has no receipt for {key}")
            sid = session["id"] if session else uuid.uuid4().hex
            store = self.logs / "sessions" / (sid + ".json")
            history = json.loads(store.read_text()) if store.exists() else dict(model=model, keys=[], messages=[])
            if session and not store.exists():
                raise RuntimeError(f"Missing history for resumed session {sid}")
            if history["keys"] and history["keys"][-1] == key:
                answer = history["messages"][-1]["content"]  # completed before the receipt was written
                meta = history.get("last_meta")
            else:
                messages = history["messages"] + [dict(role="user", content=prompt)]
                answer, meta = "", None
                marker = base.with_suffix(".filtered")
                if marker.exists():
                    raise ContentFiltered(f"Content filter already recorded for {key}")
                with self.slots:
                    for _ in range(3):
                        message, meta = chat(model, messages, effort=EFFORT, max_tokens=8000,
                                             timeout=self.timeout, tag=str(key))
                        answer = text_of(message)
                        if meta.get("finish") == "content_filter":
                            answer = ""  # a cut-off reply is not used, and the prompt is not sent again
                            break
                        if answer:
                            break
                judgment = any(part in str(key) for part in ("/fresh-reader/", "/fresh/", "/participant/"))
                if not answer and judgment:
                    # Kept as an unparseable answer. A content-filtered judgment is later excluded
                    # and replaced with a different scenario; other empty answers score as misses.
                    answer = f"[no answer returned; finish_reason={(meta or {}).get('finish')}]"
                elif not answer:
                    if (meta or {}).get("finish") == "content_filter":
                        _save(marker, dict(key=key, model=model, served=meta))
                        raise ContentFiltered(f"Content filter on {key}")
                    raise ApiError(f"Empty assistant text for {key}")
                history["messages"] = messages + [dict(role="assistant", content=answer)]
                history["keys"].append(key)
                history["last_meta"] = meta
                _save(store, history)
            turn = Turn(answer, dict(id=sid, backend=BACKEND, model=model, cwd=None), model)
            _save(receipt, dict(key=key, fingerprint=fingerprint, state="complete", model=model,
                                backend=BACKEND, prior=session, served=meta,
                                turn=dict(text=turn.text, session=turn.session, model=turn.model)))
            return turn
