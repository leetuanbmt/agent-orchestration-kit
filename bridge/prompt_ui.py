"""Prompt-first terminal front door. Explicit dashboard remains available as `aok tui`.

The presenter does not grant task permissions or implement another runner.
Only a confirmed PromptSession may initiate work. Status inspection opens
existing state read-only, and bare launch never initializes a project.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Callable

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Label, OptionList, RichLog, Static, TextArea
from textual.widgets.option_list import Option

from . import platforms, storage, project_settings
from .config import (LEGACY_AI_DIR, SETTINGS_FILE, config_dir, find_root,
                     load_project_settings, read_project_config_bytes, strict_yaml_mapping, strict_yaml_value)
from .render import terminal_safe
from .security import redact, redact_obj
from .state import overview
from .tui import Confirm

MODES = ("auto", "hybrid", "safe")
COMMANDS = {
    "/help": "Show usable commands and keyboard help",
    "/mode": "Choose execution mode",
    "/config": "Inspect settings or open guided setup",
    "/tasks": "List this project's tasks",
    "/status": "Show actual state for a task",
    "/resume": "Resume an authorized task",
    "/stop": "Stop the selected owned run",
    "/diff": "Inspect recorded changed paths and revisions",
    "/evidence": "Inspect recorded verification evidence",
    "/doctor": "Inspect local execution capability",
    "/exit": "Leave or explicitly park an owned run",
}
TASK_ID = re.compile(r"T\d{4,}\Z")


@dataclass(frozen=True)
class Workspace:
    root: Path
    status: str
    profile: str
    migration: bool = False
    missing_profile: bool = False
    allow_continue: bool = False


def _safe(value: object) -> str:
    """No executable terminal escapes, loaded secrets or absolute private-home paths."""
    text = redact(str(value), 12000)
    text = text.replace(str(Path.home()), "~")
    # Private provider/registry paths may be in files or user-supplied errors. Don't render
    # arbitrary absolute paths; project identity is given by its root name and branch.
    text = re.sub(r"(?<![\w])(?:/|~/)(?:[^\s'\"<>|]+/)+[^\s'\"<>|]*", "[private path]", text)
    return terminal_safe(text)


def inspect_workspace(start: Path | None = None) -> Workspace:
    try:
        root = find_root(start)
    except RuntimeError:
        return Workspace(Path(start or Path.cwd()).resolve(), "NOT_GIT", "not configured")
    directory = config_dir(root)
    settings = load_project_settings(root)
    local = any(read_project_config_bytes(root, f"{directory}/{name}") is not None
                for name in ("accounts.yaml", "orchestrator.yaml"))
    migration = directory == LEGACY_AI_DIR or local
    missing = settings is not None and settings.version == 2 and settings.orchestration is None
    allow_continue = bool(missing or (migration and directory != LEGACY_AI_DIR
                                      and settings is not None and settings.version == 1))
    if migration:
        return Workspace(root, "MIGRATION_REQUIRED", "not checked", True, bool(missing), allow_continue)
    if settings is None or missing:
        return Workspace(root, "SETUP_NEEDED", "not checked", False, bool(missing), allow_continue)
    if settings.version != 2 or not isinstance(settings.orchestration, dict):
        return Workspace(root, "SETUP_NEEDED", "not checked", False, True, True)
    # Display configured names and adapters, never raw settings/accounts/auth-home paths.
    agents = settings.orchestration.get("agents", {})
    names = []
    if isinstance(agents, dict):
        for name, agent in agents.items():
            if isinstance(agent, dict):
                adapter = agent.get("adapter", "unknown")
                account = agent.get("account", "unknown")
                names.append(f"{adapter} / {account}")
    profile = ", ".join(dict.fromkeys(names))[:120] or "not configured"
    return Workspace(root, "CONFIGURED · health not checked", _safe(profile))


def _branch(root: Path) -> str:
    try:
        p = subprocess.run(["git", "-C", str(root), "branch", "--show-current"],
                           capture_output=True, text=True, timeout=2, check=False)
        return _safe(p.stdout.strip() or ("detached" if p.returncode == 0 else "unknown"))
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def _version() -> str:
    try:
        return version("agent-orchestration-kit")
    except PackageNotFoundError:
        return "development"


def _db(root: Path) -> Path | None:
    db = storage.find_store(root)
    return db if db.is_file() else None


def pending_preview(root: Path) -> dict | None:
    """Show a saved pending decision without touching its authority or migrating state."""
    path = _db(root)
    if path is None:
        return None
    try:
        with contextlib.closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT id,mode,expires_at,payload FROM prompt_questions WHERE state='PENDING'").fetchone()
        if row is None:
            return None
        import time
        if row["expires_at"] <= time.time():
            return None
        payload = _parse(row["payload"])
        question = payload.get("question")
        if not isinstance(question, dict) or question.get("id") != row["id"]:
            return None
        return {"id": row["id"], "reason": question.get("reason", ""), "mode": row["mode"],
                "options": question.get("options", []), "source": question.get("source", ""), "risk": question.get("risk"), "kind": question.get("kind"), "scope": question.get("scope"), "revision": question.get("revision"), "recommendation": question.get("recommendation"), "recommendation_reason": question.get("recommendation_reason"), "run_id": question.get("run_id")}
    except (sqlite3.Error, ValueError, OSError):
        return None


def _task_row(root: Path, task: str) -> tuple[dict, dict]:
    if not TASK_ID.fullmatch(task):
        raise ValueError("Use an explicit task ID, e.g. T0001.")
    path = _db(root)
    if path is None:
        raise ValueError("No tasks recorded for this project.")
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT id, state, spec, failure, updated_at FROM tasks WHERE id=?",
                          (task,)).fetchone()
        if row is None:
            raise ValueError("Task not found in this project.")
        attempt = con.execute(
            "SELECT n, outcome, changes, verification FROM attempts WHERE task_id=? ORDER BY n DESC LIMIT 1",
            (task,)).fetchone()
    return dict(row), dict(attempt or {})


def _parse(raw: Any) -> dict:
    if not raw:
        return {}
    data = json.loads(raw) if isinstance(raw, str) else raw
    return data if isinstance(data, dict) else {}


def inspect_task(root: Path, verb: str, task: str) -> str:
    row, attempt = _task_row(root, task)
    state = _safe(row["state"])
    if verb == "/status":
        # Do not echo arbitrary stored task objective or failure contents (may contain secrets).
        next_action = f"\nReview the receipt, then run aok tui or the explicit human review command for {task}." if state in {"REVIEW", "APPROVED"} else ""
        return f"{task} · {state}\nLatest attempt: {attempt.get('n', 'not run')} · {_safe(attempt.get('outcome') or 'unknown')}\nDetails: /evidence {task} · /diff {task}{next_action}"
    changes = _parse(attempt.get("changes"))
    verification = _parse(attempt.get("verification"))
    head = changes.get("verified_head") or changes.get("head_after") or "unrecorded"
    # No raw patch/output, private path, user prompt or arbitrary tool log is emitted by
    # this inspection path. Source code may contain secrets that pattern redaction cannot know.
    head = head if isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40,64}", head) else "unrecorded"
    if verb == "/diff":
        files = changes.get("files", [])
        safe_paths = []
        for name in files if isinstance(files, list) else []:
            if not isinstance(name, str) or name.startswith(("/", "~")) or ".." in Path(name).parts:
                safe_paths.append("[path withheld]")
            elif re.search(r"(?:auth|credential|secret|token|password|\.env)", name, re.I):
                safe_paths.append("[sensitive path withheld]")
            else:
                safe_paths.append(_safe(name))
        return "\n".join([f"{task} · recorded change · {state}", f"Revision: {head}",
                          *(safe_paths or ["No recorded changed paths."]),
                          "Raw patch withheld here to avoid disclosing unknown secrets."])
    checks = verification.get("checks", [])
    rendered = []
    for index, check in enumerate(checks if isinstance(checks, list) else [], 1):
        if isinstance(check, dict):
            result = "PASS" if check.get("passed") is True else "FAIL" if check.get("passed") is False else "UNKNOWN"
            exit_code = check.get("exit_code")
            rendered.append(f"Check {index}: {result} · exit {exit_code if isinstance(exit_code, int) else 'unknown'}")
    status = verification.get("status")
    allowed_status = {"VERIFIED", "FAILED", "BLOCKED", "SKIPPED", "UNKNOWN", "NOT_RUN",
                      "REVIEW_ONLY", "BUSINESS_UNDERSTANDING_HOLD", "EXTERNAL_EFFECT_HOLD"}
    status = status if status in allowed_status else "UNKNOWN"
    if status == "VERIFIED":
        from .review import current_head, content_hashes
        from .security import validate_pattern
        from .config import load_config
        hashes = changes.get("after_hashes")
        try:
            if not isinstance(hashes, dict) or not hashes:
                status = "UNKNOWN (no current-input binding)"
            elif current_head(root) != head:
                status = "STALE (revision changed)"
            else:
                protected = load_config(root).protected_paths
                for name in hashes:
                    if validate_pattern(name, root, protected) != name:
                        raise ValueError("unsafe recorded path")
                if content_hashes(root, list(hashes)) != hashes:
                    status = "STALE (changed input)"
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
            status = "UNKNOWN (cannot recheck receipt)"
    return "\n".join([f"{task} · recorded evidence · {state}", f"Revision: {head}",
                      f"Verification: {status} (recorded; not a fresh release verdict)",
                      *(rendered or ["No executed check receipt."]),
                      "Raw command output and private paths withheld."])


def inspect_tasks(root: Path) -> str:
    db = _db(root)
    if db is None:
        return "No tasks recorded for this project."
    data = overview(db, None, 50)
    lines = [f"{_safe(row['id'])}  {_safe(row['state'])}" for row in data["tasks"]]
    return "\n".join(lines or ["No tasks recorded for this project."])


@dataclass
class ConfigProposal:
    key: str
    old: str
    new: str
    before: dict[str, bytes | None]
    registry: dict
    rendered: bytes


def prepare_config(root: Path, command: str) -> ConfigProposal:
    """Preview one bounded operational setting; never grant permission or set a secret."""
    key, sep, value = command.partition(" ")
    if not sep or not value.strip():
        raise ValueError("Use /config runtime.max_attempts 2 or /config artifacts.paths.<type> <relative path>.")
    from .artifact_layout import ARTIFACT_TYPES
    allowed = {"runtime.max_attempts", "runtime.retry_backoff_s"} | {
        f"artifacts.paths.{name}" for name in ARTIFACT_TYPES
    }
    if key not in allowed:
        raise ValueError("This setting is outside the bounded editor. Use the explicit human configuration command.")
    before = project_settings.snapshot(root)
    raw = before[SETTINGS_FILE]
    if raw is None or any(v is not None for k, v in before.items() if k != SETTINGS_FILE):
        raise ValueError("Consolidate legacy settings with guided setup first.")
    data = strict_yaml_mapping(raw.decode())
    if data.get("version") != 2:
        raise ValueError("Version 2 settings required.")
    parts = key.split(".")
    container = data
    for item in parts[:-1]:
        container = container.setdefault(item, {})
        if not isinstance(container, dict):
            raise ValueError("Invalid setting parent.")
    new = strict_yaml_value(value)
    if key.startswith("artifacts.paths.") and not isinstance(new, str):
        raise ValueError("Artifact path must be a relative path template.")
    if key.startswith("runtime.") and (type(new) not in (int, float) or new < 0):
        raise ValueError("Runtime value must be numeric and non-negative.")
    old = container.get(parts[-1], "(default)")
    container[parts[-1]] = new
    registry = project_settings.onboarding_registry()
    rendered = project_settings.serialize(data, registry, root)
    return ConfigProposal(key, _safe(old), _safe(new), before, registry, rendered)


def apply_config(root: Path, proposal: ConfigProposal) -> None:
    # Reuse existing locking, compare-and-swap and backup mechanism under the
    # registry lock. Never re-compute a new proposal from a stale confirmation.
    from .cli import _write_config_changes
    def writer():
        return _write_config_changes(root, {SETTINGS_FILE: proposal.rendered}, proposal.before)
    project_settings.with_registry(proposal.registry, proposal.registry, writer)


def inspect_config(workspace: Workspace) -> str:
    settings = load_project_settings(workspace.root)
    if settings is None:
        return f"{SETTINGS_FILE} · {workspace.status}"
    return "\n".join([
        f"{SETTINGS_FILE} · {workspace.status}",
        f"Profile: {workspace.profile}",
        f"Runtime max_attempts: {settings.runtime.max_attempts}",
        f"Runtime retry_backoff_s: {settings.runtime.retry_backoff_s}",
        f"Verification confinement: {settings.runtime.verify_sandbox}",
        *(f"artifacts.paths.{name}: {_safe(path)}"
          for name, path in sorted(settings.artifacts.paths.items())),
        "Source: canonical project settings (defaults shown for unset runtime values).",
        "Edit: /config artifacts.paths.<type> <relative path> or /config runtime.max_attempts <number>.",
    ])


class Composer(TextArea):
    BINDINGS = [Binding("enter", "send_prompt", "Send", show=False, priority=True),
                Binding("shift+enter,ctrl+j", "add_line", "New line", show=False, priority=True),
                Binding("ctrl+c,ctrl+d", "request_exit", "Stop / exit", show=False, priority=True),
                Binding("delete", "delete_right", show=False), Binding("super+c", "copy", show=False),
                *[b for b in TextArea.BINDINGS if not set(b.key.split(",")) & {"enter", "shift+enter", "ctrl+j", "ctrl+c", "ctrl+d"}]]

    class Submitted(Message):
        def __init__(self, value: str):
            self.value = value
            super().__init__()

    def action_send_prompt(self) -> None:
        self.post_message(self.Submitted(self.text))

    def action_add_line(self) -> None:
        self.insert("\n")

    def action_request_exit(self) -> None:
        self.app.action_request_exit()


class ModeChoice(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "dismiss(None)", "Close")]
    DEFAULT_CSS = """
    ModeChoice { align: center middle; }
    ModeChoice > Vertical { width: 54; max-width: 100%; height: auto; padding: 1 2;
                            background: $surface; }
    ModeChoice Button { width: 100%; margin-bottom: 1; }
    """
    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label("Execution mode")
            yield Button("Hybrid · review meaningful decisions", id="hybrid")
            yield Button("Auto · within already authorized scope", id="auto")
            yield Button("Safe · confirm each bounded write", id="safe")
            yield Button("Cancel", id="cancel")
    @on(Button.Pressed)
    def select_mode(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id if event.button.id in MODES else None)


@dataclass
class ExitRequest:
    setup: bool = False
    draft: str = ""


class PromptApp(App[ExitRequest]):
    TITLE = "AOK"
    BINDINGS = [
        Binding("escape", "close_menu", "Close menu", show=False),
        Binding("ctrl+c", "request_exit", "Stop / exit", priority=True),
        Binding("ctrl+d", "request_exit", "Exit", priority=True),
    ]
    CSS = """
    Screen { background: $background; }
    #header { height: auto; padding: 0 1; color: $text; text-style: bold; }
    #context { height: auto; padding: 0 1; color: $text-muted; }
    #transcript { height: 1fr; min-height: 4; margin: 1 0 0 0; padding: 0 1;
                  background: $background; border: none; }
    #commands { display: none; height: auto; max-height: 5; border: none; padding: 0 1; }
    #commands.visible { display: block; }
    #composer { height: 3; margin: 0 1; border: none; background: $surface; }
    #composer:focus { border: none; }
    #hint { height: 1; color: $text-muted; padding: 0 1; }
    """

    def __init__(self, workspace: Workspace, mode: str = "hybrid", draft: str = "",
                 history: list[str] | None = None, session_factory: Callable | None = None):
        super().__init__(ansi_color=True)
        if mode not in MODES:
            raise ValueError("Unknown mode")
        self.workspace = workspace
        self.mode = mode
        self.draft = draft
        self.history = list(history or [])
        self.session_factory = session_factory
        self.session = None
        self.bridge = None
        self.busy = False
        self.task_id: str | None = None
        self._user_closing = False
        self._watching: set[str] = set()

    def compose(self) -> ComposeResult:
        yield Static(f"AOK  ·  {_version()}", id="header", markup=False)
        yield Static("", id="context", markup=False)
        yield RichLog(id="transcript", markup=False, highlight=False, wrap=True, min_width=20,
                      max_lines=300)
        yield OptionList(id="commands")
        yield Composer(self.draft, id="composer", show_line_numbers=False, soft_wrap=True,
                       highlight_cursor_line=False, placeholder="What would you like to do?")
        yield Static("Enter send · Shift+Enter / Ctrl+J newline · / commands", id="hint", markup=False)

    def on_mount(self) -> None:
        self._refresh_context()
        for line in self.history:
            self.query_one("#transcript", RichLog).write(Text(line))
        if not self.history:
            msg = "What would you like to do?"
            if self.workspace.status in {"SETUP_NEEDED", "MIGRATION_REQUIRED"}:
                msg += "\nSet up this project first with /config, or type your goal to keep it as a draft."
            elif self.workspace.status == "NOT_GIT":
                msg += "\nThis directory is not a Git project. Use /config for an explicit initialization choice."

            self._say(msg)
        if self.workspace.status.startswith("CONFIGURED"):
            pending = pending_preview(self.workspace.root)
            if pending:
                if pending["mode"] in MODES:
                    self.mode = pending["mode"]
                    self._refresh_context()
                self._say(f"Pending decision {pending['id']} · saved {pending['mode']} mode; scope is revalidated before any answer is accepted.")
                self._render_question(pending)
        self.query_one("#composer", Composer).focus()

    def _active(self) -> bool:
        return self.busy or bool(self.bridge and any(not t.done() for t in self.bridge._runs.values()))

    def _refresh_context(self) -> None:
        flag = self.workspace.status
        if platforms.execution_block_reason():
            flag += " · execution unavailable"
        self.query_one("#context", Static).update(
            f"{_safe(self.workspace.root.name)} · {_branch(self.workspace.root)}  |  "
            f"{self.mode}  |  {flag}\n{self.workspace.profile}")

    def _say(self, value: object) -> None:
        line = _safe(value)
        self.history.append(line)
        self.query_one("#transcript", RichLog).write(Text(line))

    @on(TextArea.Changed, "#composer")
    def changed(self, event: TextArea.Changed) -> None:
        text = event.text_area.text
        menu = self.query_one("#commands", OptionList)
        menu.clear_options()
        matches = [name for name in COMMANDS if name.startswith(text)] if re.fullmatch(r"/[a-z]*", text) else []
        if matches:
            menu.add_options([Option(f"{name:<10} {COMMANDS[name]}", id=name) for name in matches])
        menu.set_class(bool(matches), "visible")

    @on(OptionList.OptionSelected, "#commands")
    def choose_command(self, event: OptionList.OptionSelected) -> None:
        composer = self.query_one("#composer", Composer)
        if event.option_id in COMMANDS:
            composer.load_text(event.option_id)
            composer.move_cursor(composer.document.end)
            composer.focus()
        self.action_close_menu()

    def action_close_menu(self) -> None:
        self.query_one("#commands", OptionList).remove_class("visible")
        self.query_one("#composer", Composer).focus()

    def _open_setup(self, draft: str) -> None:
        self.exit(ExitRequest(setup=True, draft=draft))

    def _ensure_session(self):
        if self.session is None:
            if self.session_factory:
                self.session = self.session_factory(self.workspace.root, self.mode)
            else:
                from .service import Bridge
                from .prompt_session import PromptSession
                self.bridge = Bridge(self.workspace.root, initialize_project=False)
                self.session = PromptSession(self.bridge, mode=self.mode)
            if getattr(self.session, "mode", self.mode) in MODES:
                self.mode = getattr(self.session, "mode", self.mode)
                self._refresh_context()
        return self.session

    @on(Composer.Submitted)
    def submit(self, event: Composer.Submitted) -> None:
        composer = self.query_one("#composer", Composer)
        text = event.value if not event.value.lstrip().startswith("/") else event.value.strip()
        if not text.strip():
            return
        self.action_close_menu()
        if self.workspace.status == "NOT_GIT":
            if text == "/config" or not text.startswith("/"):
                self.push_screen(Confirm(f"Initialize a Git repository in {self.workspace.root.name}? This writes .git only."),
                                 lambda yes: self.run_worker(self._init_git(event.value if not text.startswith("/") else ""), group="init") if yes else self._say("Cancelled. No repository created; draft retained."))
                return
            if text not in {"/help", "/mode"}:
                self._say("No Git repository. Use /config first.")
                return
        if not text.startswith("/") and self.workspace.status in {"SETUP_NEEDED", "MIGRATION_REQUIRED"}:
            self._open_setup(event.value)
            return
        if text == "/config" and self.workspace.status in {"SETUP_NEEDED", "MIGRATION_REQUIRED"}:
            self._open_setup("")
            return
        if self._active() and text not in {"/tasks", "/help", "/status", "/stop", "/exit"} and not text.startswith(("/status ", "/diff ", "/evidence ", "/stop ")):
            self._say("One run at a time. Use /status or /stop.")
            return
        composer.load_text("")
        # Do not echo the raw prompt (it may include a credential); only explicit slash commands.
        if text.startswith("/"):
            self._say("> " + text)
        else:
            self._say("You submitted a prompt.")
        self.run_worker(self._dispatch(text), group="commands", exclusive=False, exit_on_error=False)

    def _set_mode(self, mode: str | None) -> None:
        if mode not in MODES:
            return
        if self._active():
            self._say("Mode cannot change during an active run.")
            return
        try:
            if pending_preview(self.workspace.root) and not self.session:
                raise ValueError("Resolve the saved question before changing mode.")
            if self.session:
                self.session.set_mode(mode)
            self.mode = mode
            self._refresh_context()
            self._say(f"Mode for future tasks: {mode}")
        except (ValueError, RuntimeError) as exc:
            self._say(str(exc))

    def _selected(self, arg: str) -> str:
        task = arg.strip() or self.task_id or (self.session.task_id if self.session else None)
        if not task:
            raise ValueError("Supply a task ID from /tasks, e.g. T0001.")
        if not TASK_ID.fullmatch(task):
            raise ValueError("Invalid task ID.")
        return task

    def _render_question(self, q: dict) -> None:
        self._say(f"{q.get('id')} · {q.get('run_id', 'pending')} · {q.get('risk')} · {q.get('kind')}\n{q.get('reason')}\nSource: {q.get('source')}\nScope: {q.get('scope')} · revision: {q.get('revision')}")
        for i, opt in enumerate(q.get("options", []), 1):
            if isinstance(opt, dict):
                self._say(f"{i}. {opt.get('label')} — {opt.get('consequence')}")
        self._say(f"Recommendation: {q.get('recommendation')} · {q.get('recommendation_reason')}\nReply with a choice, free text, defer or cancel.")

    async def _show_result(self, result: Any) -> None:
        from dataclasses import asdict
        self._say(f"{result.status}: {result.message}")
        if result.task_id:
            self.task_id = result.task_id
            self._say(f"Task {result.task_id} · /status {result.task_id} · /diff {result.task_id} · /evidence {result.task_id}")
            if result.status in {"REVIEW", "APPROVED"}:
                self._say("A human review/approval is required. Use explicit aok tui or the established review/approve command.")
            if self.bridge and result.task_id in self.bridge._runs and result.task_id not in self._watching:
                self._watching.add(result.task_id)
                self.run_worker(self._watch_run(result.task_id), group="monitor", exit_on_error=False)
        if result.sources:
            self._say("Sources: " + ", ".join(map(str, result.sources)))
        if result.question:
            self._render_question(asdict(result.question))

    async def _watch_run(self, task_id: str) -> None:
        try:
            worker = self.bridge._runs.get(task_id) if self.bridge else None
            if worker is not None:
                await asyncio.shield(worker)
            if self.bridge and not self._user_closing:
                status = await self.bridge.task_status(task_id)
                self._say(f"{task_id} · {status['state']} (recorded) · /diff {task_id} · /evidence {task_id}")
                if status["state"] in {"REVIEW", "APPROVED"}:
                    self._say("Human review/approval required. Run aok tui or the established review/approve command.")
        except (ValueError, OSError, RuntimeError, asyncio.CancelledError):
            pass
        finally:
            self._watching.discard(task_id)

    async def _dispatch(self, text: str) -> None:
        verb, _, arg = text.partition(" ")
        try:
            if text.startswith("/"):
                if verb not in COMMANDS:
                    self._say("Unavailable command. Use /help for the currently supported commands.")
                    return
                if verb == "/exit":
                    self.action_request_exit()
                elif verb == "/help":
                    self._say("\n".join(f"{k:<10} {v}" for k, v in COMMANDS.items()))
                elif verb == "/mode":
                    if arg:
                        if arg not in MODES:
                            self._say("Choose auto, hybrid, or safe.")
                        else:
                            self._set_mode(arg)
                    else:
                        self.push_screen(ModeChoice(), self._set_mode)
                elif verb == "/config":
                    if arg:
                        if self._active():
                            raise ValueError("Finish or park the active run before editing settings.")
                        proposal = await asyncio.to_thread(prepare_config, self.workspace.root, arg)
                        self.push_screen(Confirm(f"Apply {proposal.key}?\n"
                                                 f"{proposal.old} → {proposal.new}\n"
                                                 "Only settings.yaml changes; authorization does not expand."),
                                         lambda yes: self.run_worker(self._apply_config(proposal), group="config") if yes else self._say("Cancelled. Settings unchanged."))
                    else:
                        self._say(await asyncio.to_thread(inspect_config, self.workspace))
                        self._say(f"Mode: {self.mode}")
                elif verb == "/doctor":
                    self._say(platforms.execution_block_reason() or "Execution platform available. Provider authentication not checked; use an authorized provider command before execution.")
                elif verb == "/tasks":
                    self._say(await asyncio.to_thread(inspect_tasks, self.workspace.root))
                elif verb in {"/status", "/diff", "/evidence"}:
                    if verb == "/status" and not arg and not self.task_id:
                        self._say(await asyncio.to_thread(inspect_tasks, self.workspace.root))
                    else:
                        self._say(await asyncio.to_thread(inspect_task, self.workspace.root, verb, self._selected(arg)))
                elif verb == "/resume":
                    if self._active():
                        self._say("A run is active.")
                        return
                    self.busy = True
                    try:
                        session = self._ensure_session()
                        if self.bridge:
                            self.bridge.recover()
                        await self._show_result(await session.resume(self._selected(arg)))
                    finally:
                        self.busy = False
                elif verb == "/stop":
                    task = self._selected(arg)
                    if not self.session:
                        self._say("No owned run in this session. Inspect task state; no process was stopped.")
                        return
                    self.push_screen(Confirm(f"Stop owned run {task}?"), lambda yes: self.run_worker(self._stop(task), group="stop") if yes else None)
                return
            if self._active():
                self._say("A run is active.")
                return
            self.busy = True
            try:
                session = self._ensure_session()
                pending = session.pending
                if pending:
                    choice = text
                    if text.isdigit() and 1 <= int(text) <= len(pending.options):
                        choice = pending.options[int(text)-1].id
                    result = await session.answer(pending.id, choice)
                else:
                    # Preserve exact user text including multiline paste.
                    result = await session.submit(text)
                await self._show_result(result)
            finally:
                self.busy = False
        except (ValueError, RuntimeError, OSError, sqlite3.Error, KeyError) as exc:
            self._say(f"BLOCKED: {exc}")

    async def _init_git(self, draft: str) -> None:
        if self.workspace.status != "NOT_GIT":
            return
        root = self.workspace.root
        try:
            result = await asyncio.to_thread(subprocess.run, ["git", "init", "-q", str(root)],
                                             cwd=root, capture_output=True, text=True, timeout=10)
            if result.returncode:
                raise ValueError("Git initialization failed.")
            self.workspace = inspect_workspace(root)
            self._open_setup(draft)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            self._say(f"BLOCKED: {exc}")

    async def _apply_config(self, proposal: ConfigProposal) -> None:
        try:
            if self._active():
                raise ValueError("Settings cannot change during an active run.")
            await asyncio.to_thread(apply_config, self.workspace.root, proposal)
            self.workspace = inspect_workspace(self.workspace.root)
            if self.bridge:
                self.bridge.reload_config()
            self._refresh_context()
            self._say("Confirmed setting saved.")
        except (ValueError, RuntimeError, OSError) as exc:
            self._say(f"BLOCKED: {exc}")

    async def _stop(self, task: str) -> None:
        if self.session:
            try:
                await self._show_result(await self.session.stop(task))
            except (ValueError, RuntimeError, OSError) as exc:
                self._say(f"BLOCKED: {exc}")

    def action_request_exit(self) -> None:
        if self._user_closing:
            return
        if self._active():
            self.push_screen(Confirm("Park the owned run and exit?"), lambda yes: self.run_worker(self._exit_cleanly(), group="exit") if yes else None)
        elif not self.session and not self.bridge:
            self._user_closing = True
            self.exit(ExitRequest(draft=self.query_one("#composer", Composer).text))
        else:
            self.run_worker(self._exit_cleanly(), group="exit")

    async def _exit_cleanly(self) -> None:
        self._user_closing = True
        if self.session and hasattr(self.session, "shutdown"):
            await self.session.shutdown()
        elif self.bridge:
            self.bridge.stop()
            await self.bridge.shutdown()
        self.exit(ExitRequest(draft=self.query_one("#composer", Composer).text))

    async def on_unmount(self) -> None:
        if self.session and not self._user_closing and hasattr(self.session, "shutdown"):
            await self.session.shutdown()
        elif self.bridge and not self._user_closing:
            self.bridge.stop()
            await self.bridge.shutdown()


def run_prompt(mode: str = "hybrid") -> None:
    """Inline transcript; guided setup only after a request. Draft survives setup Cancel."""
    from .onboarding import run_onboarding
    draft = ""
    history: list[str] = []
    while True:
        try:
            workspace = inspect_workspace()
        except (ValueError, RuntimeError, OSError) as exc:
            sys.exit(f"Configuration blocked: {_safe(exc)}\nRun aok config-check for guidance.")
        app = PromptApp(workspace, mode, draft, history)
        result = app.run(inline=True, inline_no_clear=True)
        if result is None or not result.setup:
            return
        draft = result.draft
        mode = app.mode
        history = app.history
        # Fresh app on return, no task launch or hidden model call.
        completed = run_onboarding(workspace.root, migration=workspace.migration,
                                   allow_continue=workspace.allow_continue,
                                   existing_profile_missing=workspace.missing_profile)
        history.append("Setup completed. Review your retained draft and press Enter to submit."
                       if completed else "Setup cancelled. Your draft is retained.")
