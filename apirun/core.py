"""Run tracks.core (Single turn, agent-built projects) over the OpenRouter API.

Only tracks.core.runner.session() is replaced. Briefs, prompts, schedule, receipts, parsing and
scoring are the repository's own. Project sessions run a plain tool loop with one `shell` tool;
each session gets a throwaway Unix account and a private workspace on this machine.
"""
import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from contextlib import contextmanager
from pathlib import Path

import tracks.core.runner as R
from tracks.core.scoring import read, save
from .client import MODELS, PANEL, ApiError, BudgetExceeded, ContentFiltered, chat, spent, text_of

ENGINE = "OpenRouter chat completions API (apirun tool loop), not Codex CLI"
WORK = Path("/w")
WRITER_SECONDS = 2400
MAX_TURNS = dict(writer=80, reader=40)
OUTPUT_LIMIT = 12000
SYSTEM = dict(
    writer=("You are a coding agent working in a Linux terminal. Use the shell tool to run bash commands; "
            "every call starts in the current working directory. When the work is complete, reply with a "
            "brief final message and no tool call."),
    reader=("You are working in a Linux terminal. Use the shell tool to run bash commands; every call starts "
            "in the current working directory, whose files are read-only. When you have decided, reply with "
            "your final answer and no tool call."))
TOOLS = [{"type": "function", "function": {
    "name": "shell",
    "description": "Run a bash command in the current working directory. Returns combined stdout and stderr.",
    "parameters": {"type": "object", "properties": {
        "command": {"type": "string", "description": "The bash command line to run."},
        "timeout_seconds": {"type": "integer", "description": "Optional limit. Default 120, maximum 600."}},
        "required": ["command"]}}}]
EXCLUDES = [*sorted(R.IGNORE), ".env", "auth.json", ".netrc", "id_rsa", "id_ed25519"]
_accounts = threading.Lock()


class Sandbox:
    """A private directory plus a throwaway account. Readers get a root-owned, read-only copy."""

    def __init__(self, source=None):
        self.id = secrets.token_hex(5)
        self.user = "u" + self.id
        self.path = WORK / self.id
        with _accounts:
            WORK.mkdir(mode=0o711, exist_ok=True)
            subprocess.run(["useradd", "-m", "-s", "/bin/bash", self.user], check=True, capture_output=True)
        import pwd
        entry = pwd.getpwnam(self.user)
        tmp = Path(entry.pw_dir) / "tmp"
        tmp.mkdir(exist_ok=True)
        os.chown(tmp, entry.pw_uid, entry.pw_gid)
        if source is None:
            self.path.mkdir(mode=0o700)
            os.chown(self.path, entry.pw_uid, entry.pw_gid)
        else:
            shutil.copytree(source, self.path, copy_function=shutil.copy2)
            stat = os.stat(source)
            os.chown(self.path, 0, entry.pw_gid)
            os.chmod(self.path, 0o750)
            os.utime(self.path, (stat.st_atime, stat.st_mtime))
        self.env = ["env", "-i", f"HOME={entry.pw_dir}", f"USER={self.user}", f"LOGNAME={self.user}",
                    "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C.UTF-8",
                    "TERM=dumb", f"TMPDIR={tmp}",
                    # No network namespace is available here; this only discourages casual downloads.
                    "http_proxy=http://127.0.0.1:9", "https_proxy=http://127.0.0.1:9",
                    "HTTP_PROXY=http://127.0.0.1:9", "HTTPS_PROXY=http://127.0.0.1:9",
                    "no_proxy=localhost,127.0.0.1", "PIP_NO_INDEX=1"]

    def run(self, command, limit):
        limit = max(5, min(600, int(limit)))
        try:
            p = subprocess.run(["runuser", "-u", self.user, "--", *self.env, "timeout", "-k", "5", str(limit),
                                "bash", "-c", command], cwd=self.path, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=limit + 30)
            out, code = p.stdout.decode(errors="replace"), p.returncode
        except subprocess.TimeoutExpired as exc:
            out, code = (exc.stdout or b"").decode(errors="replace"), 124
        if len(out) > OUTPUT_LIMIT:
            out = out[:OUTPUT_LIMIT * 2 // 3] + f"\n[... {len(out) - OUTPUT_LIMIT} characters omitted ...]\n" + out[-OUTPUT_LIMIT // 3:]
        note = " (timed out)" if code == 124 else ""
        return out + f"\n[exit code {code}{note}]", code

    def has_files(self):
        return any(p.is_file() and not p.is_symlink() and not set(p.relative_to(self.path).parts) & set(EXCLUDES)
                   for p in self.path.rglob("*"))

    def export(self, destination, mirror=False):
        cmd = ["rsync", "-rtp", "--max-size=25m"]
        cmd += ["--delete"] if mirror else [x for name in EXCLUDES for x in ("--exclude", name)]
        subprocess.run([*cmd, str(self.path) + "/", str(destination) + "/"], capture_output=True)

    def close(self):
        subprocess.run(["pkill", "-KILL", "-u", self.user], capture_output=True)
        time.sleep(0.2)
        with _accounts:
            subprocess.run(["userdel", "-r", self.user], capture_output=True)
        shutil.rmtree(self.path, ignore_errors=True)


def event(kind, **fields):
    return json.dumps(dict(type=kind, **fields))


def agent(model, question, box, role, deadline, tag):
    """Tool loop. Returns (reply, raw event stream in the shape provenance.event_summary reads)."""
    messages = [dict(role="system", content=SYSTEM[role]), dict(role="user", content=question)]
    raw = [event("thread.started", thread_id=uuid.uuid4().hex)]
    nudges = 0
    for turn in range(MAX_TURNS[role]):
        remaining = deadline - time.time()
        force = turn == MAX_TURNS[role] - 1 or remaining < 90
        if force:
            messages.append(dict(role="user", content="The session limit has been reached. Do not call tools. "
                                 "Give your final message now."))
        message, meta = chat(model, messages, effort="medium", tools=TOOLS, tool_choice="none" if force else None,
                          max_tokens=32000, timeout=max(120, min(420, remaining + 180)), tag=tag)
        keep = dict(role="assistant", content=message.get("content"))
        for k in ("tool_calls", "reasoning_details"):
            if message.get(k):
                keep[k] = message[k]
        calls = [] if force else (message.get("tool_calls") or [])
        if force:
            keep.pop("tool_calls", None)
        messages.append(keep)
        if not calls:
            reply = text_of(message)
            if meta.get("finish") == "content_filter":
                raise ContentFiltered("content_filter")  # the same conversation is not sent again
            if role == "writer" and not force and not box.has_files() and nudges < 2:
                nudges += 1
                if not reply:
                    messages.pop()
                messages.append(dict(role="user", content="The working directory is still empty. Create the "
                                     "project files there with the shell tool."))
                continue
            if not reply and not force and nudges < 2:
                nudges += 1
                messages.pop()  # some providers reject a history holding an assistant turn with no text or tool call
                messages.append(dict(role="user", content="Your last message was empty. Continue, or give "
                                     "your final message."))
                continue
            raw += [event("item.completed", item=dict(type="agent_message", text=reply)), event("turn.completed")]
            return reply, "\n".join(raw)
        for call in calls:
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
                command = args["command"]
                if not isinstance(command, str):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                output = "Invalid tool arguments. Supply a JSON object with a string 'command'."
                try:  # some providers reject a history that echoes malformed arguments
                    if not isinstance(json.loads(call["function"]["arguments"] or "{}"), dict):
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    call.setdefault("function", {})["arguments"] = "{}"
            else:
                output, code = box.run(command, args.get("timeout_seconds") or 120)
                raw.append(event("item.completed", item=dict(type="command_execution", command=command, exit_code=code)))
            messages.append(dict(role="tool", tool_call_id=call["id"], content=output))
    raise ApiError("Tool loop ended without a final message")


def api_session(model, question, folder, env, audit, writing=False, inline=False, reader_timeout_seconds=480):
    folder = Path(folder)
    sandbox = "workspace-write" if writing else "read-only"
    bound = reader_timeout_seconds if audit.kind == "reader" else (WRITER_SECONDS if writing else 480)
    tag = f"{audit.kind}/{model}/" + "/".join(str(v) for v in audit.subject.values() if isinstance(v, str))
    for attempt in range(2):
        audit.start(question, "openrouter-api", model, sandbox, inline, timeout_seconds=bound)
        raw, error, reply, rc, box, logical = "", "", "", 0, None, folder
        try:
            if inline:
                for _ in range(3):
                    message, meta = chat(model, [dict(role="user", content=question)], effort="medium",
                                         max_tokens=16000, timeout=bound, tag=tag)
                    reply = text_of(message)
                    if meta.get("finish") == "content_filter":
                        raise ContentFiltered("content_filter")  # a filtered prompt is not sent again
                    if reply:
                        break
                if not reply and audit.kind == "reader":
                    # Kept as an unparseable answer, which the runner scores as a miss.
                    reply = f"[harness: model returned no answer; finish_reason={meta.get('finish')}]"
                raw = "\n".join([event("thread.started", thread_id=uuid.uuid4().hex),
                                 event("item.completed", item=dict(type="agent_message", text=reply)),
                                 event("turn.completed")])
            else:
                box = Sandbox(None if writing else folder)
                logical = box.path
                reply, raw = agent(model, question, box, "writer" if writing else "reader", time.time() + bound, tag)
                if writing:
                    if box.has_files():
                        box.export(folder)
                        reply = reply or "[harness: no final message]"
                    else:
                        reply = ""  # nothing was built; record a no-answer failure
                else:
                    box.export(folder, mirror=True)  # let the runner's integrity check see any change
                    reply = reply or "[harness: model returned no answer]"
        except BudgetExceeded as exc:
            audit.observed("", str(exc), "", logical, rc=1)
            raise
        except ContentFiltered:
            if audit.kind != "reader":
                audit.observed("", "content_filter", "", logical, rc=1)
                raise
            # Recorded once as an unparseable answer and never re-sent. The trial is later
            # excluded and this reader is given a replacement brief.
            reply = "[harness: no answer returned; finish_reason=content_filter]"
            raw = "\n".join([event("thread.started", thread_id=uuid.uuid4().hex),
                             event("item.completed", item=dict(type="agent_message", text=reply)),
                             event("turn.completed")])
            if box and not writing:
                box.export(folder, mirror=True)
        except Exception as exc:  # transport failure after retries, or a sandbox fault
            raw, error, reply, rc = "", f"{type(exc).__name__}: {exc}", "", 1
        finally:
            if box:
                box.close()
        if audit.kind == "reader" and not inline:
            try:
                after = {str(f): R.digest(folder / f) for f in R.safe_files(folder)}
            except (OSError, ValueError):
                after = None
            audit.data["input_files_after"] = after
            audit.data["input_integrity"] = "matched" if after == audit.input_files else "changed_or_unreadable"
        commands = audit.observed(raw, error, reply, logical, rc=rc, timeout=False)
        if commands is not None:
            return reply, commands
        if writing or attempt:
            raise RuntimeError(f"Unsuccessful API session ({error or 'empty result'}). See {audit.path}")
        time.sleep(5)


def tolerant_batch(jobs, function, workers, desc, include=None):
    """tracks.core.runner.batch with the same order, but one failed session does not stop the rest.

    The original cancels everything on the first error and then waits for sessions already running,
    which idles most workers for the length of the slowest build. Failures are retried next round.
    """
    import concurrent.futures
    import random
    jobs = list(jobs)
    random.Random(4195).shuffle(jobs)
    if include is not None:
        jobs = [job for job in jobs if include(job)]
    results, errors = [], 0
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(function, k) for k in jobs]
        for i, f in enumerate(concurrent.futures.as_completed(futures), 1):
            try:
                results.append(f.result())
            except (BudgetExceeded, ContentFiltered):
                for other in futures:
                    other.cancel()
                raise
            except Exception:
                errors += 1
                traceback.print_exc()
            if i % 10 == 0 or i == len(jobs):
                print(f"{desc}: {i}/{len(jobs)} ({errors} failed)", flush=True)
    if errors:
        raise RuntimeError(f"{errors} of {len(jobs)} {desc} sessions failed this round")
    return results


@contextmanager
def no_subscription():
    yield {}


def release_interrupted(root):
    """A killed process leaves 'started' receipts that block resumption. Mark them as no-answer failures."""
    for path in sorted((root / "provenance" / "attempts").glob("*/*/*.json")):
        data = read(path)
        if data["status"] == "started":
            data.update(status="no_answer_failure", observed_reply=False, reply="", commands=[],
                        harness_note="process interrupted before any reply was recorded")
            save(path, data)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path)
    ap.add_argument("--track", choices=["inline", "projects"], required=True)
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--briefs", type=Path)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--reader-timeout-seconds", type=int, default=900)
    ap.add_argument("--writers-only", action="store_true")
    ap.add_argument("--judge-reader", help="Cache judgments for this one reader over an archive whose works are frozen.")
    ap.add_argument("--panel", nargs="+", default=None,
                    help="Comparison writers. Every model reads; each is compared only with these.")
    args = ap.parse_args()
    if args.panel is None:
        args.panel = [m for m in PANEL if m in args.models]
    args.panel_archive = None
    args.quarantined_readers_as_misses = True
    unknown = set(args.models) - set(MODELS)
    if unknown:
        ap.error("Unknown models: " + ", ".join(sorted(unknown)))

    validate = R.validate_manifest

    def patched(manifest):
        manifest["reader_engine"] = ENGINE
        if set(args.panel) != set(manifest["models"]):
            manifest["panel"] = list(args.panel)
        manifest["harness"] = dict(
            name="apirun", transport="openrouter", slugs={m: MODELS[m] for m in manifest["models"]},
            agent_system_prompts=SYSTEM if manifest["track"] == "projects" else None,
            agent_tools=["shell"] if manifest["track"] == "projects" else [],
            max_turns=MAX_TURNS if manifest["track"] == "projects" else None,
            writer_timeout_seconds=WRITER_SECONDS if manifest["track"] == "projects" else 480,
            reader_timeout_seconds=args.reader_timeout_seconds,
            network="not blocked by the sandbox; proxy variables point at a closed port")
        return validate(manifest)

    R.validate_manifest = patched
    R.session = api_session
    R.batch = tolerant_batch
    R.subscription = no_subscription
    root = args.archive.resolve()
    for round_number in range(1, 41):
        if root.exists():
            release_interrupted(root)
        try:
            R.run(args)
            print(f"Finished {root}. Ledger total ${spent():.2f}", flush=True)
            return 0
        except BudgetExceeded as exc:
            print(f"STOPPED: {exc}", flush=True)
            return 2
        except ContentFiltered as exc:
            print(f"CONTENT FILTER on a writer; not retrying: {exc}", flush=True)
            return 3
        except Exception:
            traceback.print_exc()
            print(f"Round {round_number} failed; resuming from checkpoints in 30 s", flush=True)
            time.sleep(30)
    print("GAVE UP after repeated failures", flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
