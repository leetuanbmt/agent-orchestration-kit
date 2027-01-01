"""Terminal dashboard (`aok` without a subcommand) for the human side of the bridge.

One screen of panels: what needs you, every task, the selected task's detail, agents,
accounts and the executor's quota. Enter opens actions for the selected visible row.
Run/resume uses the same Bridge owner as CLI/MCP; closing the TUI parks its active runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from rich.markup import escape
from rich.syntax import Syntax
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (Button, DataTable, Footer, Input, Label, OptionList, ProgressBar,
                             Select, Static)
from textual.widgets.option_list import Option

from . import accounts, install, platforms, runtime
from .accounts import display_name
from .config import (AI_DIR, LEGACY_AI_DIR, SETTINGS_FILE, config_dir, find_root,
                     load_project_settings, read_project_config_bytes)
from .progress import attention_rank, exception_of, pause_reason
from .render import (ATTENTION, STYLE, account_rows, quota_text, remaining_pct,
                     safe_display_data, terminal_safe)
from .service import Bridge, REBINDABLE, project_tasks
from .state import NotFound
from .security import redact

TERMINAL = {"DONE", "CANCELLED", "BLOCKED"}
CURSOR = "❯"
TUI_ATTENTION = {**ATTENTION, "REWORK": "resume after rework"}
ROW_LIMIT = 200


def attention_kind(summary: dict[str, Any]) -> str | None:
    if summary["state"] in {"RUNNING", "VERIFYING"} and summary.get("runner_alive") is False:
        return "runner_dead"
    return exception_of(summary["state"], bool(summary.get("needs_human_approval")), summary.get("failure"))


ACTION_KEYS = {
    "run_task": "g", "resume_task": "t", "approve": "a", "review": "v",
    "patch": "p", "move": "m", "cancel_task": "c", "login": "l",
    "use_account": "u", "clear_account": "x", "remove_account": "d", "add_account": "n",
}
CONFIG_FILES = {
    "settings": (SETTINGS_FILE, "Runtime, project account references, roles, workflow and IDE intent · 1"),
}
NO_SELECTION = getattr(Select, "NULL", getattr(Select, "BLANK", None))


def account_detail(listing: dict[str, Any], agents: list[dict[str, Any]], key: str) -> Text:
    """The Detail panel for the account row `key` (an `account_rows` key)."""
    cells = dict(account_rows(listing)).get(key)
    out = Text()
    if cells is None:
        return out
    for label, value in zip(("Account", "Provider", "Source", "Logged in", "State", "Quota",
                             "Home"), cells, strict=True):
        out.append(f"{label:<12}", style="dim")
        out.append_text(Text(terminal_safe(value.plain if isinstance(value, Text) else value),
                             style=value.style if isinstance(value, Text) else ""))
        out.append("\n")
    acc = next((a for a in listing["accounts"] if a["name"] == key), None)
    if acc is None:  # not usable here; the row says why
        return out
    out.append(f"{'Slots':<12}", style="dim")
    out.append(f"{acc.get('max_concurrency', 1)}\n")
    users = [f"{a['agent']} ({', '.join(a['roles']) or 'no role'})" for a in agents
             if a["account"] == key]
    out.append(f"{'Agents':<12}", style="dim")
    out.append(terminal_safe(", ".join(users)) or "-")
    out.append("\n")
    if acc.get("last_error"):
        out.append(f"\nLast error: {terminal_safe(acc['last_error'])}\n", style="red")
    if acc.get("logged_in") is False:
        out.append(f"\nNeeds you: log in  (Enter for actions, or aok "
                   f"account-login {terminal_safe(key)})\n", style="bold yellow")
    return out


def detail_text(result: dict[str, Any], tries: int) -> Text:
    """`result` is `task_result`, whose `attempts` is the attempt list; `tries` is the budget used."""
    result = safe_display_data(result)
    out = Text()
    out.append(f"agent {result['agent'] or '-'} · account {result['account'] or '-'}"
               f" · tries {tries}/{result['max_attempts']}"
               f" · risk {result['spec'].get('risk_level', 'normal')}\n\n", style="dim")
    out.append(result["spec"]["objective"] + "\n")
    kind = result.get("kind") or result["spec"].get("kind", "routine")
    if kind != "routine":
        out.append(f"Intent: {kind.replace('_', ' ')}\n", style="dim")
    if member := result.get("member"):
        out.append(f"Responsible member (local label): {member}\n", style="bold")
    if handoffs := result.get("handoffs"):
        last = handoffs[-1]
        out.append(f"Latest handoff: {last.get('reason', '')}\n", style="dim")
    if result["spec"].get("acceptance_criteria"):
        out.append("\nAcceptance criteria\n", style="bold")
        for criterion in result["spec"]["acceptance_criteria"]:
            out.append(f"  • {criterion}\n")
    if result.get("review_pending"):
        out.append("\nReviewer active: wait for the recorded decision.\n", style="bold yellow")
    elif attention_kind(result) == "runner_dead":
        out.append(f"\nRunner stopped (not observed). Inspect evidence and use a trusted terminal to reconcile: aok status {result['task_id']}; then recover if permitted.\n", style="bold yellow")
    elif attention_kind(result) and (need := TUI_ATTENTION.get(result["state"])):
        out.append(f"\nNeeds you: {need}  (Enter for actions)\n", style="bold yellow")
    if effect := result.get("external_effect"):
        out.append(f"External effect: {effect['status']}\n", style="yellow")
        if result["state"] in {"FAILED", "REWORK", "PAUSED"} and effect["status"] != "NOT_APPLIED":
            out.append("Resume held. Human must use aok reconcile-effect with independent evidence.\n",
                       style="bold yellow")
    if result.get("workflow_id"):
        out.append(f"Workflow: {result['workflow_id']}  ·  aok workflow-status {result['workflow_id']}\n")
    if result["spec"].get("depends_on"):
        out.append("Dependencies: " + ", ".join(result["spec"]["depends_on"]) + "\n")

    if result.get("failure"):
        out.append(f"\n{result['failure']}\n", style="red")
    last = result["attempts"][-1] if result["attempts"] else None
    if not last:
        out.append("\nNo recorded attempt or verification.\n", style="yellow")
    if last:
        verification = last.get("verification") or {}
        out.append(f"\nAttempt {last['n']} ({last['kind']}): {last['outcome'] or 'running'}\n",
                   style="bold")
        if verification:
            out.append(f"Verification status: {verification.get('status') or 'UNKNOWN'}\n",
                       style="green" if verification.get("passed") is True else "yellow")
        checks = verification.get("checks", [])
        if checks:
            passed = sum(c.get("passed") is True for c in checks)
            out.append(f"  {passed}/{len(checks)} recorded checks passed\n", style="bold")
        else:
            out.append("  No verification checks recorded; quality is not verified.\n", style="yellow")
        for check in checks:
            ok = check.get("passed") is True
            out.append(("  PASS " if ok else "  FAIL "), style="green" if ok else "red")
            out.append(str(check.get("command", ""))[:200] + "\n")
        if verification.get("scope_assurance") == "SNAPSHOT_ONLY":
            out.append("Snapshot only; exclusive task checkout required.\n", style="dim")
        for violation in verification.get("scope_violations", []):
            out.append(f"  scope: {violation}\n", style="red")
        stat = (last.get("changes") or {}).get("stat")
        if stat:
            out.append("\n" + stat.rstrip() + "\n", style="dim")
    for review in result.get("reviews", [])[-2:]:
        out.append(f"\nReview {review.get('decision')}: {review.get('notes', '')}\n",
                   style="italic")
    return out


def task_actions(row: dict[str, Any], *, review_pending: bool = False) -> list[tuple[str, str]]:
    """(action, label) a human can take on a task in this state, most likely first."""
    state = row["state"]
    actions = []
    if state == "READY":
        actions.append(("run_task", "Run task"))
    effect_held = (row.get("spec", {}).get("external_effect") and
                   row.get("external_effect_status") != "NOT_APPLIED")
    if state in {"REWORK", "FAILED", "PAUSED"} and not effect_held:
        actions.append(("resume_task", "Resume or retry"))
    if state == "APPROVED" and row["needs_human"]:
        actions.append(("approve", "Approve and close"))
    if state == "REVIEW" and not review_pending:
        actions.append(("review", "Review: approve / rework / block"))
    actions.append(("patch", "View patch / evidence"))
    if state in REBINDABLE:
        actions.append(("move", "Move to another agent"))
    if state not in {"DONE", "CANCELLED"}:  # a BLOCKED task is closed by cancelling it
        actions.append(("cancel_task", "Cancel"))
    return actions


def cli_argv(*args: str) -> list[str]:
    """This install's CLI. -P keeps the project directory off sys.path: a project with its own
    `bridge/` package (the kit's old checkout, for one) would otherwise shadow this one."""
    return [sys.executable, "-P", "-m", "bridge", *args]


def account_actions(key: str) -> list[tuple[str, str]]:
    if ":" in key:  # a switcher home, a copied-token profile or a CLI without an account
        return [("add_account", "Add an account")]
    return [("login", "Log in"), ("use_account", "Open a shell as this account"),
            ("clear_account", "Mark available again"), ("remove_account", "Remove"),
            ("add_account", "Add another account")]


class Confirm(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "dismiss(False)", "Close")]

    def __init__(self, question: str):
        super().__init__()
        self.question = terminal_safe(question)

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.question, markup=False)
            with Horizontal(classes="buttons"):
                yield Button("Yes", variant="warning", id="yes")
                yield Button("No", id="no")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    @on(Button.Pressed)
    def done(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


class Ask(ModalScreen[dict[str, str] | None]):
    """A small form: an optional choice and an optional required text field."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Close")]

    def __init__(self, title: str, field: str | None, choices: list[str] | None = None, *,
                 explicit_choice: bool = False, required_text: bool = True):
        super().__init__()
        self.title_text, self.field, self.choices = terminal_safe(title), field, choices
        self.explicit_choice, self.required_text = explicit_choice, required_text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.title_text, markup=False)
            if self.choices:
                yield Select([(terminal_safe(c), c) for c in self.choices],
                             value=NO_SELECTION if self.explicit_choice else self.choices[0],
                             allow_blank=self.explicit_choice, id="choice")
            if self.field:
                yield Input(placeholder=self.field, id="text")
            with Horizontal(classes="buttons"):
                yield Button("OK", variant="primary", id="ok")
                yield Button("Cancel", id="cancel")

    def _submit(self) -> None:
        text = self.query_one("#text", Input).value.strip() if self.field else ""
        if self.field and self.required_text and not text:
            self.notify(f"{self.field} is required", severity="error")
            return
        selected = self.query_one("#choice", Select).value if self.choices else ""
        if self.choices and selected is NO_SELECTION:
            self.notify("Choose a decision explicitly", severity="error")
            return
        choice = str(selected)
        self.dismiss({"choice": choice, "text": text})

    @on(Input.Submitted)
    def submitted(self) -> None:
        self._submit()

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self._submit()
        else:
            self.dismiss(None)


class ActionMenu(ModalScreen[str | None]):
    """Enter on a row: only the actions that fit it, so no key has to be remembered."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Close")]

    def __init__(self, title: str, actions: list[tuple[str, str]]):
        super().__init__()
        self.title_text, self.actions = title, actions

    def compose(self) -> ComposeResult:
        menu = OptionList(*[Option(label, id=action) for action, label in self.actions],
                          id="menu", classes="dialog")
        menu.border_title = terminal_safe(self.title_text)
        yield menu

    @on(OptionList.OptionSelected)
    def chosen(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


class PatchView(ModalScreen[None]):
    BINDINGS = [Binding("escape,q", "app.pop_screen", "Close")]

    def __init__(self, task_id: str, patch: str, note: str = ""):
        super().__init__()
        self.task_id, self.patch, self.note = task_id, patch, note

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="patch") as box:
            box.border_title = f"{self.task_id} · patch"
            if self.note:
                yield Static(Text(terminal_safe(self.note), style="yellow"))
            if self.patch:
                yield Static(Syntax(terminal_safe(self.patch), "diff", word_wrap=True))
            elif not self.note:
                yield Static("No recorded patch changes.")
        yield Footer()


class SettingsView(ModalScreen[None]):
    BINDINGS = [Binding("escape,q,s", "app.pop_screen", "Close"),
                Binding("1,e", "app.edit_config('settings')", "Project settings"),
                Binding("k", "app.check_config", "Check configuration")]

    def __init__(self, body: Any):
        super().__init__()
        self.body = body

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="patch") as box:
            box.border_title = "Settings"
            yield Static(self.body)
        yield Footer()


class InfoView(ModalScreen[None]):
    """Read-only operator tools; open independently of active task execution."""
    BINDINGS = [Binding("escape,q", "app.pop_screen", "Close")]

    def __init__(self, title: str, body: Text):
        super().__init__()
        self.title_text, self.body = title, body

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="patch") as box:
            box.border_title = self.title_text
            yield Static(self.body)
        yield Footer()


class BridgeApp(App[None]):
    TITLE = "aok"
    CSS = """
    $hi: #9bb9ff;
    Screen { background: $background; }
    #workspace-nav { height: auto; min-height: 1; padding: 0 1; background: $surface; color: $text; }
    #action-context { height: auto; min-height: 1; max-height: 3; padding: 0 1;
                      background: $surface; color: $text; }
    #probe-state { height: auto; min-height: 1; padding: 0 1; color: $text-muted; }
    #empty-tasks { height: auto; padding: 0 1; color: $text-muted; }
    ModalScreen { background: $background 60%; }
    OptionList > .option-list--option-highlighted { background: $hi 40%; color: $text; }
    .panel { border: none; border-top: solid $panel-lighten-2; border-title-color: $text;
             border-title-style: bold; padding: 0 1; background: $background; }
    .panel:focus, .panel:focus-within { border-top: solid $hi; border-title-color: $hi; }
    #workspace { height: 1fr; }
    #summary-bar { height: auto; min-height: 1; padding: 0 1; background: $surface; color: $text; }
    #left { width: 4fr; min-width: 38; }
    #left.compact, #detail.compact, #side.compact { width: 1fr; min-width: 0; }
    #needs { height: auto; max-height: 40%; }
    #tasks { height: 1fr; }
    #detail { width: 3fr; min-width: 30; }
    #detail-text { width: 100%; height: auto; }
    #side { width: 2fr; min-width: 32; }
    #search { border: none; border-bottom: solid $panel-lighten-2; margin-bottom: 0; }
    #search:focus { border-bottom: solid $hi; }
    #agents { height: auto; max-height: 40%; }
    #accounts { height: 1fr; }
    #quota-row { height: 2; border: none; border-top: solid $panel-lighten-2; padding: 0 1; }
    #quota { width: 1fr; }
    #quota Bar { width: 1fr; }
    #quota Bar > .bar--bar, #quota Bar > .bar--complete { color: $hi; }
    #quota-label { width: auto; padding-left: 2; }
    Screen.compact #quota-row { height: 1; border: none; padding: 0 1; }
    Screen.compact #quota { display: none; }
    Screen.compact #quota-label { width: 1fr; padding-left: 0; }
    DataTable { background: $background; overflow-x: hidden; }
    DataTable > .datatable--cursor { background: $hi 30%; color: $text; text-style: bold; }
    .dialog { width: 90%; max-width: 70; height: auto; max-height: 90%; padding: 1 2; border: round $hi;
              border-title-color: $hi; background: $surface; }
    .buttons { height: auto; margin-top: 1; }
    .buttons Button { width: 1fr; min-width: 9; margin-right: 1; }
    Confirm, Ask, ActionMenu, PatchView, SettingsView, InfoView { align: center middle; }
    .patch { width: 95%; height: 90%; border: round $hi; border-title-color: $hi;
             background: $surface; padding: 0 1; }
    """
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("question_mark", "help", "Keys"),
        Binding("slash", "search", "Search"),
        Binding("1,f1", "pane('tasks')", "Tasks", show=False),
        Binding("2,f2", "pane('detail')", "Evidence", show=False),
        Binding("3,f3", "pane('accounts')", "Accounts", show=False),
        Binding("4,f4", "projects", "Projects", show=False),
        Binding("5,f5", "providers", "Providers", show=False),
        Binding("s", "settings", "Settings"),
        Binding("r", "refresh", "Refresh"),
        Binding("g", "run_task", "Run", show=False),
        Binding("t", "resume_task", "Resume", show=False),
        Binding("a", "approve", "Approve", show=False),
        Binding("v", "review", "Review", show=False),
        Binding("p", "patch", "Patch", show=False),
        Binding("m", "move", "Move", show=False),
        Binding("c", "cancel_task", "Cancel", show=False),
        Binding("l", "login", "Login", show=False),
        Binding("u", "use_account", "Shell", show=False),
        Binding("x", "clear_account", "Clear", show=False),
        Binding("n", "add_account", "Add account", show=False),
        Binding("d", "remove_account", "Remove", show=False),
        Binding("e", "edit_config", "Edit config", show=False),
    ]
    TASK_ACTIONS = {"run_task", "resume_task", "approve", "review", "patch", "move", "cancel_task"}
    ACCOUNT_ACTIONS = {"login", "use_account", "clear_account", "remove_account"}

    def __init__(self, bridge: Bridge):
        super().__init__()
        self.bridge = bridge
        self.observer = platforms.execution_block_reason()
        self.selected: str | None = None
        self.query_text = ""
        self.opened = False
        self.compact_layout = False
        self._workspace_mounted = False
        self._layout_width = 80
        self.active_pane = "tasks"
        self.detail_target: tuple[str, str] | None = None
        self._row_signatures: dict[str, Any] = {}
        self._stopped: set[str] = set()
        self._accounts_busy = False
        self._quota_known = False
        self._account_error: str | None = None
        self._task_error: str | None = None
        self._last_task_refresh: str | None = None
        self._last_account_refresh: str | None = None
        # Latest listings, kept for the account Detail view without re-probing logins.
        self.accounts_listing: dict[str, Any] = {"accounts": [], "codex_switch": {
            "homes": [], "profiles": []}}
        self.agents_listing: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Static("AOK · loading workspace…", id="summary-bar", markup=False)
        yield Static("1 Tasks · 2 Evidence · 3 Accounts · 4 Projects · 5 Providers",
                     id="workspace-nav", markup=False)
        with Horizontal(id="workspace"):
            with Vertical(id="left"):
                yield Input(placeholder="/ search tasks", id="search")
                yield self._panel(DataTable(id="needs", cursor_type="row", show_header=True),
                                  "Needs you")
                yield self._panel(DataTable(id="tasks", cursor_type="row", show_header=True),
                                  "Tasks")
                yield Static("", id="empty-tasks", markup=False)
            with VerticalScroll(id="detail", classes="panel") as detail:
                detail.border_title = "Detail"
                yield Static("Select a task or an account", id="detail-text")
            with Vertical(id="side"):
                yield self._panel(DataTable(id="agents", cursor_type="row", show_header=True),
                                  "Agents")
                yield self._panel(DataTable(id="accounts", cursor_type="row",
                                            show_header=True), "Accounts")
        yield Static("Loading operator actions…", id="action-context", markup=False)
        yield Static("Tasks: loading · Accounts: loading", id="probe-state", markup=False)
        # Not "bar": ProgressBar's own inner Bar widget already uses that id.
        with Horizontal(id="quota-row"):
            yield ProgressBar(total=100, show_eta=False, show_percentage=False, id="quota")
            yield Static("quota UNKNOWN", id="quota-label")
        yield Footer()

    @staticmethod
    def _panel(widget: DataTable, title: str) -> DataTable:
        widget.add_class("panel")
        widget.border_title = title
        widget.show_cursor = False
        return widget

    def on_mount(self) -> None:
        for name in ("needs", "tasks"):
            table = self.query_one(f"#{name}", DataTable)
            table.add_column("", key="cur", width=1)
            table.add_column("Task", key="task")
            table.add_column("State", key="state")
            table.add_column("Objective", key="objective")
        self.query_one("#agents", DataTable).add_columns("", "Agent", "Roles")
        self.query_one("#accounts", DataTable).add_columns("", "Account", "State")
        self._workspace_mounted = True
        self._layout(self.size.width)
        self.action_refresh()
        self.set_interval(3, self.refresh_tasks)
        self.set_interval(30, self.refresh_agents)

    def _layout(self, width: int) -> None:
        """Keep task, evidence and account panes readable at ordinary terminal widths."""
        self._layout_width = max(width, 1)
        self.compact_layout = width < 112
        self.screen_stack[0].set_class(self.compact_layout, "compact")
        self.query_one("#quota", ProgressBar).display = self._quota_known and not self.compact_layout
        for pane, selector in (("tasks", "#left"), ("detail", "#detail"), ("accounts", "#side")):
            widget = self.query_one(selector)
            widget.set_class(self.compact_layout, "compact")
            widget.display = not self.compact_layout or pane == self.active_pane

    def on_resize(self, event: Any) -> None:
        if self._workspace_mounted and self.query("#workspace"):
            previous = self.compact_layout
            self._layout(event.size.width)
            if previous != self.compact_layout and self.compact_layout:
                self.action_pane(self.active_pane)
            self.refresh_tasks()

    def action_pane(self, pane: str) -> None:
        self.active_pane = pane
        self._layout(self._layout_width)
        target = {"tasks": "#tasks", "detail": "#detail", "accounts": "#accounts"}[pane]
        if pane == "tasks" and self.selected:
            # Resizing or returning to Tasks must not silently put focus on a different task.
            table = self.query_one("#tasks", DataTable)
            if any(row.value == self.selected for row in table.rows):
                table.move_cursor(row=table.get_row_index(self.selected))
        self.query_one(target).focus()
        if pane == "tasks":
            self.call_after_refresh(self.refresh_tasks)
        self._update_operator_context()

    def _visible_actions(self, row: dict[str, Any]) -> list[tuple[str, str]]:
        actions = task_actions(row, review_pending=row["id"] in self.bridge._runs and row["state"] == "REVIEW")
        if self.observer:
            return [(key, label) for key, label in actions if key == "patch"]
        if self.bridge._reload_error is not None or self._task_error:
            return [(key, label) for key, label in actions if key in {"patch", "cancel_task"}]
        return actions

    def _update_operator_context(self) -> None:
        # Always preserve the actual selected item. Navigation does not change task ownership.
        try:
            nav = Text()
            for pane, label in (("tasks", "1 Tasks"), ("detail", "2 Evidence"), ("accounts", "3 Accounts")):
                if nav:
                    nav.append("  ")
                nav.append(label, style="bold reverse" if pane == self.active_pane else "")
            nav.append("  4 Projects  5 Providers", style="dim")
            self.query_one("#workspace-nav", Static).update(nav)
            status = Text("Tasks: ", style="dim")
            if self._task_error:
                status.append("REFRESH FAILED (stale)", style="bold red")
            else:
                status.append(self._last_task_refresh or "loading")
            if self.bridge._reload_error is not None:
                status.append(" · CONFIG BLOCKED", style="bold red")
            status.append("  ·  Accounts: ", style="dim")
            if self._accounts_busy:
                status.append("checking…")
            elif self._account_error:
                status.append("REFRESH FAILED (stale)", style="bold red")
            else:
                status.append(self._last_account_refresh or "loading")
            self.query_one("#probe-state", Static).update(status)

            focus = self._focus_id()
            if focus == "accounts" and (key := self._account_key()):
                actions = [] if self.observer or self._account_error else account_actions(key)
                label = key.partition(":")[-1] or key
            elif focus in {"needs", "tasks"} and (key := self._focused_task()):
                row = self.bridge.store.get(key)
                label, actions = f"{key} · {'STOPPED' if key in self._stopped else row['state']}", self._visible_actions(row)
            elif self.active_pane == "detail" and self.detail_target:
                label, actions = f"{self.detail_target[1]} · read evidence", []
            else:
                label, actions = "No selected row", []
            hints = Text()
            hints.append(terminal_safe(label), style="bold")
            if self.observer:
                hints.append("  ·  Observer: task execution disabled", style="yellow")
            if actions:
                hints.append("  ·  Enter actions   ", style="dim")
                for action, label in actions[:2]:
                    hints.append(f"{ACTION_KEYS.get(action, '')} ", style="bold")
                    hints.append(label + "   ")
            elif focus == "accounts":
                hints.append("  ·  n Add account / 5 Providers" if not self.observer else "  ·  2 Details")
            elif self.active_pane == "tasks":
                hints.append("  ·  / Search · r Refresh")
            else:
                hints.append("  ·  1 Tasks")
            self.query_one("#action-context", Static).update(hints)
        except (NotFound, ValueError, RuntimeError, KeyError, OSError):
            # A later refresh re-establishes the selected row; never redirect an open menu.
            return

    # ---- data ------------------------------------------------------------------------------

    def action_refresh(self) -> None:
        self.refresh_tasks()
        self.refresh_agents()

    def _matches(self, t: dict[str, Any]) -> bool:
        q = self.query_text.lower()
        return not q or any(q in str(t[k] or "").lower()
                            for k in ("task_id", "state", "agent", "objective", "account", "member", "workflow_id")
                            if k in t)

    def _cursor_key(self, name: str) -> str | None:
        table = self.query_one(f"#{name}", DataTable)
        if not table.row_count or not table.is_valid_coordinate(table.cursor_coordinate):
            return None
        try:
            row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
            return row_key.value if row_key is not None else None
        except (KeyError, IndexError):
            return None

    def _focused_task(self) -> str | None:
        name = self._focus_id()
        return self._cursor_key(name) if name in {"needs", "tasks"} else None

    def _clear_detail(self, message: str = "Select a task or account") -> None:
        self.detail_target = None
        self.query_one("#detail").border_title = "Detail"
        self.query_one("#detail-text", Static).update(Text(message))

    def _select_task(self, key: str | None) -> None:
        self.selected = key
        for table in self.screen_stack[0].query("#needs, #tasks").results(DataTable):
            for row in table.rows:
                cursor = CURSOR if row.value == key else ""
                if table.get_cell(row, "cur") != cursor:
                    table.update_cell(row, "cur", cursor)
        if key:
            if self.detail_target != ("task", key):
                self.query_one("#detail-text", Static).update(Text(f"Loading {key} evidence…"))
            self.detail_target = ("task", key)
            self.show_detail(key)
        elif not self.detail_target or self.detail_target[0] == "task":
            self._clear_detail("No task selected. Change or clear the search to continue.")
        self.refresh_bindings()
        self._update_operator_context()

    @work(exclusive=True, group="tasks")
    async def refresh_tasks(self) -> None:
        b = self.bridge
        try:
            b.reload_config()
            counts = b.store.task_counts()
            rows = b.store.list(limit=ROW_LIMIT)
            query = self.query_text.strip().upper()
            if re.fullmatch(r"T\d+", query) and not any(t["id"] == query for t in rows):
                with contextlib.suppress(NotFound):
                    rows.append(b.store.get(query))
            summaries = {t["id"]: b._summary(t) for t in rows}
            tasks = [summary for summary in summaries.values() if self._matches(summary)]
            candidates = {}
            truncated = False
            for state in TUI_ATTENTION:
                if count := counts.get(state, 0):
                    truncated |= count > ROW_LIMIT
                    candidates.update((t["id"], t) for t in b.store.list(state, min(count, ROW_LIMIT)))
            # Read all live execution candidates, not merely the newest history window.
            active_rows = [row for row in b.store.recovery_candidates()
                           if row["state"] in {"RUNNING", "VERIFYING"}]
            candidates.update((t["id"], t) for t in active_rows)
            if query and re.fullmatch(r"T\d+", query):
                candidates.update((t["id"], t) for t in rows if t["id"] == query)
            observed = {}
            for key, row in candidates.items():
                observed[key] = summaries.get(key) or b._summary(row)
            active = sum(observed[row["id"]]["runner_alive"] is True for row in active_rows)
            ranked = [summary for summary in observed.values() if attention_kind(summary)]
            ranked.sort(key=lambda t: (*attention_rank(attention_kind(t), pause_reason(t.get("failure"))),
                                       t.get("updated_at") or 0, t["task_id"]))
            needs_total = len(ranked)
            needs = [summary for summary in ranked if self._matches(summary)][:ROW_LIMIT]
        except (ValueError, OSError, RuntimeError, KeyError) as exc:
            error = terminal_safe(redact(str(exc), 300))
            if self._task_error != error:
                self.notify(escape(f"Task refresh failed: {error}"), severity="error")
            self._task_error = error
            self._update_operator_context()
            return
        self._task_error = None
        self._stopped = {t["task_id"] for t in ranked if attention_kind(t) == "runner_dead"}
        self._last_task_refresh = datetime.now().strftime("%H:%M:%S")
        total = sum(counts.values())
        needs_label = f"{'≥' if truncated else ''}{needs_total}"
        self._fill_tasks("needs", needs)
        self._fill_tasks("tasks", tasks)
        need_table = self.query_one("#needs", DataTable)
        need_table.border_title = f"Needs you ({len(needs)}" + (
            f" of {needs_label}" if not self.query_text and (len(needs) < needs_total or truncated) else "") + ")"
        if not needs and need_table.has_focus:
            self.query_one("#tasks", DataTable).focus()
        need_table.display = bool(needs)
        empty = self.query_one("#empty-tasks", Static)
        empty.display = not tasks
        empty.update("No matching tasks. Press / and clear the filter." if self.query_text else
                     "No tasks yet. Use aok create <spec.json> or aok plan; see aok --help.")
        suffix = f" of {total}" if len(tasks) < total else ""
        self.query_one("#tasks").border_title = f"Tasks ({len(tasks)}{suffix})"
        name = b.root.name
        name = terminal_safe(name)
        self.title = f"{name} · {needs_label} need you" if needs_total else f"{name} · aok"
        summary = Text()
        summary.append("AOK  ", style="bold")
        summary.append(name, style="bold")
        summary.append(f"  ·  {total} tasks  ·  ")
        summary.append(f"{needs_label} need you", style="bold yellow" if needs_total else "dim")
        summary.append(f"  ·  {active} active  ·  {counts.get('DONE', 0)} done")
        if self.observer:
            summary.append("  ·  observer", style="yellow")
        if self.query_text:
            summary.append(f"  ·  {len(tasks)} visible (filtered)", style="cyan")
        self.query_one("#summary-bar", Static).update(summary)
        if not self.opened or self.focused is None:
            self.opened = True
            self.query_one("#needs" if needs else "#tasks").focus()
        if self._focus_id() in {"needs", "tasks"}:
            self._select_task(self._focused_task())
        elif self.detail_target and self.detail_target[0] == "task":
            # A task inspected in Evidence remains by ID and refreshes as its actual state changes.
            self.show_detail(self.detail_target[1])
        if self.selected and self.query_text and not any(self.selected == t["task_id"] for t in tasks + needs):
            self._select_task(None)
        self._update_operator_context()

    def _fill_tasks(self, name: str, tasks: list[dict[str, Any]]) -> None:
        table = self.query_one(f"#{name}", DataTable)
        # A hidden compact pane can have a zero/stale width during resize. Drive
        # calculation from the last terminal Resize event, not the hidden widget.
        pane_width = self._layout_width if self.compact_layout else int(self._layout_width * 4 / 9)
        available = max(8, pane_width - 26)
        signature = (available, tuple((t["task_id"], t["state"], t["objective"], t.get("runner_alive")) for t in tasks))
        if self._row_signatures.get(name) == signature:
            return
        selected = self._cursor_key(name)
        self._row_signatures[name] = signature
        with table.prevent(DataTable.RowHighlighted):
            table.clear()
            for t in tasks:
                stopped = attention_kind(t) == "runner_dead"
                state = Text("STOPPED" if stopped else t["state"], style="bold red" if stopped else STYLE.get(t["state"], ""))
                objective = Text(terminal_safe((t["objective"].splitlines() or [""])[0]), no_wrap=True)
                objective.truncate(available, overflow="ellipsis")
                table.add_row(CURSOR if t["task_id"] == self.selected else "", t["task_id"], state,
                              objective, key=t["task_id"])
            if selected in {t["task_id"] for t in tasks}:
                table.move_cursor(row=table.get_row_index(selected))

    def refresh_agents(self) -> None:
        if not self._accounts_busy:
            self._accounts_busy = True
            self._update_operator_context()
            self.refresh_accounts()

    @work(thread=True, exclusive=False, group="accounts")
    def refresh_accounts(self) -> None:
        b = self.bridge
        try:
            listing = b.list_accounts()
            logins = {a["name"]: a.get("logged_in") for a in listing["accounts"]}
            agents = b.list_agents(logins)
            if self.is_running:
                self.call_from_thread(self._account_success, agents, listing)
        except Exception as exc:
            # A provider probe may finish while the user is quitting; the UI no longer
            # exists in that case, and its shutdown must not be treated as a fatal refresh.
            if self.is_running:
                with contextlib.suppress(RuntimeError):
                    self.call_from_thread(self._account_failure, str(exc))
        finally:
            if self.is_running:
                with contextlib.suppress(RuntimeError):
                    self.call_from_thread(self._account_finished)

    def _account_finished(self) -> None:
        self._accounts_busy = False
        self._update_operator_context()

    def _account_failure(self, error: str) -> None:
        error = terminal_safe(redact(error, 300))
        if self._account_error != error:
            self.notify(escape(f"Account refresh failed: {error}"), severity="error", timeout=10)
        self._account_error = error
        if self.detail_target and self.detail_target[0] == "account":
            self.show_account(self.detail_target[1])
        self.refresh_bindings()
        self._update_operator_context()

    def _account_success(self, agents: dict[str, Any], listing: dict[str, Any]) -> None:
        self._account_error = None
        self._last_account_refresh = datetime.now().strftime("%H:%M:%S")
        self._fill_agents(agents)
        self._fill_accounts(listing)
        if self.detail_target and self.detail_target[0] == "account":
            self.show_account(self.detail_target[1])
        self.refresh_bindings()
        self._update_operator_context()

    def _fill_agents(self, listing: dict[str, Any]) -> None:
        self.agents_listing = listing["agents"]
        agents = self.query_one("#agents", DataTable)
        selected = self._cursor_key("agents")
        with agents.prevent(DataTable.RowHighlighted):
            agents.clear()
            for a in listing["agents"]:
                dot = Text("●", style="green" if a["available"] else "red")
                agents.add_row(dot, Text(terminal_safe(a["agent"])),
                               Text(terminal_safe(", ".join(a["roles"]) or "-")), key=a["agent"])
            if selected in {k.value for k in agents.rows}:
                agents.move_cursor(row=agents.get_row_index(selected))

    def _fill_accounts(self, listing: dict[str, Any]) -> None:
        self.accounts_listing = listing
        table = self.query_one("#accounts", DataTable)
        selected = self._cursor_key("accounts")
        table.clear()
        # Copied-token profiles are never usable; homes not added and bare CLIs stay for `n`.
        for key, cells in account_rows(listing, profiles=False):
            name, provider, _, logged_in, state = cells[:5]
            usable = ":" not in key and logged_in == "yes" and state == "available"
            dot = Text("●" if ":" not in key else "○", style="green" if usable else "red"
                       if ":" not in key else "dim")
            # The panel is narrow: no Provider column (Detail has it). A name shared across
            # providers shows its id (`work@google`); a CLI without an account, its provider.
            label = key if ":" not in key else name if name != "-" else provider
            shown_state = state if ":" in key or logged_in == "yes" else (
                "logged out" if logged_in == "no" else "login unknown")
            state_text = Text(terminal_safe(shown_state.plain if isinstance(shown_state, Text) else shown_state),
                              style=shown_state.style if isinstance(shown_state, Text) else "")
            table.add_row(dot, Text(terminal_safe(label)), state_text, key=key)
        if selected in {k.value for k in table.rows}:
            table.move_cursor(row=table.get_row_index(selected))
        if table.has_focus:
            if key := self._cursor_key("accounts"):
                self.show_account(key)
            else:
                self._clear_detail("No accounts configured")
        executor = self.bridge.orch.role("executor").agents
        account = self.bridge.orch.agents[executor[0]].account if executor else None
        quota = next((a.get("quota") for a in listing["accounts"] if a["name"] == account), None)
        pct = remaining_pct(quota)
        self._quota_known = pct is not None
        self.query_one("#quota", ProgressBar).display = self._quota_known and not self.compact_layout
        self.query_one("#quota", ProgressBar).update(progress=pct or 0)
        self.query_one("#quota-label", Static).update(
            terminal_safe(f"project {self.bridge.root.name} · executor {account or '-'} · "
                          f"{quota_text(quota) if pct is not None else 'quota UNKNOWN'}"))

    @on(DataTable.RowHighlighted, "#needs, #tasks")
    def task_highlighted(self, event: DataTable.RowHighlighted) -> None:
        # Textual can emit cursor_row=-1/row_key=None when a table is emptied.
        # Ignore empty or queued highlights; refresh/focus owns the current selection.
        if event.row_key is None:
            return
        if event.data_table.has_focus and event.row_key.value == self._focused_task():
            self._select_task(event.row_key.value)

    @on(DataTable.RowHighlighted, "#accounts")
    def account_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key is None:
            return
        if event.data_table.has_focus and event.row_key.value == self._cursor_key("accounts"):
            self.show_account(event.row_key.value)
            self.refresh_bindings()
            self._update_operator_context()

    def show_account(self, key: str) -> None:
        self.detail_target = ("account", key)
        self.query_one("#detail").border_title = terminal_safe(key.partition(":")[2] or display_name(key))
        body = account_detail(self.accounts_listing, self.agents_listing, key)
        if self._account_error:
            warning = Text("Cached evidence · account refresh failed; actions held.\n\n", style="bold yellow")
            warning.append_text(body)
            body = warning
        self.query_one("#detail-text", Static).update(body)

    def on_descendant_focus(self) -> None:
        # Reflect mouse/Tab focus as well as function-key navigation.
        focus = self._focus_id()
        if focus in {"needs", "tasks", "search"}:
            self.active_pane = "tasks"
        elif focus in {"accounts", "agents"}:
            self.active_pane = "accounts"
        elif focus == "detail":
            self.active_pane = "detail"
        # Only the list you are in shows its cursor; the others keep a plain look.
        for table in self.screen.query(DataTable):
            table.show_cursor = table.has_focus
        if self._focus_id() in {"needs", "tasks"}:
            self._select_task(self._focused_task())
        elif self._focus_id() == "accounts" and (key := self._cursor_key("accounts")):
            self.show_account(key)
        self.refresh_bindings()
        self._update_operator_context()

    @work(exclusive=True, group="detail")
    async def show_detail(self, task_id: str) -> None:
        try:
            result = await self.bridge.task_result(task_id)
            tries = self.bridge.store.get(task_id)["attempts"]
        except (NotFound, ValueError, RuntimeError) as exc:
            if self.detail_target == ("task", task_id):
                self._clear_detail(f"Task details unavailable: {exc}")
            return
        if self.detail_target != ("task", task_id):
            return
        detail = self.query_one("#detail")
        label = "STOPPED" if attention_kind(result) == "runner_dead" else result["state"]
        detail.border_title = f"{task_id} · {label}"
        self.query_one("#detail-text", Static).update(detail_text(result, tries))

    # ---- keys that fit the focused row -----------------------------------------------------

    def _focus_id(self) -> str | None:
        return self.focused.id if self.focused else None

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        global_actions = self.TASK_ACTIONS | self.ACCOUNT_ACTIONS | {
            "add_account", "pane", "projects", "providers", "refresh", "settings", "search", "quit"}
        if self.screen is not self.screen_stack[0] and action in global_actions:
            return False
        if self.observer and action in (self.TASK_ACTIONS - {"patch"}) | self.ACCOUNT_ACTIONS | {"add_account"}:
            return False
        pinned = parameters[0] if parameters and isinstance(parameters[0], str) else None
        if action in self.TASK_ACTIONS:
            key = pinned or self._focused_task()
            if not key:
                return False
            try:
                row = self.bridge.store.get(key)
            except NotFound:
                return False
            return action in {a for a, _ in self._visible_actions(row)}
        if action in self.ACCOUNT_ACTIONS:
            key = pinned or self._account_key()
            return (not self._account_error and (pinned is not None or self._focus_id() == "accounts")
                    and key is not None and ":" not in key)
        if action == "add_account":
            return pinned is not None or self._focus_id() == "accounts"
        return True

    @on(DataTable.RowSelected, "#needs, #tasks, #accounts")
    async def row_selected(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value if event.row_key is not None else None
        if not key:
            return
        if event.data_table.id == "accounts":
            if self.observer or self._account_error:
                self.show_account(key)
                self.action_pane("detail")
                return
            title, actions = key.partition(":")[-1] or key, account_actions(key)
        else:
            self._select_task(key)
            title, actions = key, self._visible_actions(self.bridge.store.get(key))
        self._open_menu(title, actions, key)

    @work
    async def action_projects(self) -> None:
        self.notify("Reading registered project stores…", timeout=2)
        try:
            listing = await asyncio.to_thread(project_tasks, None, 5, self.bridge.root)
        except (ValueError, RuntimeError, OSError) as exc:
            self.notify(escape("Project discovery failed: " + redact(str(exc), 300)), severity="error")
            return
        body = Text("Registered projects (read only)\n", style="bold")
        body.append("Tasks are scoped to their Git worktree. Open another project in a new terminal; "
                    "this dashboard keeps ownership of its current runs.\n\n", style="dim")
        for project in listing["projects"]:
            body.append(terminal_safe(project["project"]) + ("  (current)" if Path(project["root"]) == self.bridge.root else "")
                        + ("  (missing)" if project.get("root_missing") else "") + "\n", style="bold cyan")
            body.append("  " + terminal_safe(project["root"]) + "\n", style="dim")
            body.append("  " + " · ".join(f"{k} {v}" for k, v in sorted(project["counts"].items())) + "\n")
            if not project.get("root_missing"):
                body.append(f"  cd {terminal_safe(shlex.quote(str(project['root'])))}  then aok tui\n\n")
        if not listing["projects"]:
            body.append("No registered project tasks yet.\n")
        if self.screen is self.screen_stack[0]:
            self.push_screen(InfoView("Projects / worktrees", body))

    @work
    async def action_providers(self) -> None:
        self.notify("Discovering trusted local executables…", timeout=2)
        try:
            rows = await asyncio.to_thread(runtime.status, self.bridge.cfg, self.bridge.root)
        except (OSError, ValueError, RuntimeError) as exc:
            self.notify(escape("Provider discovery failed: " + redact(str(exc), 300)), severity="error")
            return
        body = Text("Provider setup · local discovery (no login probe)\n", style="bold")
        body.append("Choose only the providers you need. A detected binary is not authenticated "
                    "or verified for live inference.\n\n", style="dim")
        for row in rows:
            command = row["command"]
            body.append(f"{row['label']}  ", style="bold cyan")
            body.append(("Detected · " + row["source"]) if row["executable"] else "Not installed / untrusted",
                        style="green" if row["executable"] else "yellow")
            body.append("\n")
            if not row["executable"]:
                body.append(f"  aok provider {'install' if row['managed_install_supported'] else 'guide'} {command}\n")
            body.append(f"  aok provider health {command}  ·  aok provider auth {command}\n")
        if self.observer:
            body.append("\nObserver host: install/auth/execute on a supported execution host.\n", style="yellow")
        body.append("\nReview project health: aok doctor --no-auth · aok config-check · aok health\n"
                    "Configure or authenticate only in a human terminal; no credentials are collected here.\n", style="dim")
        if self.screen is self.screen_stack[0]:
            self.push_screen(InfoView("Providers / onboarding", body))

    @work
    async def _open_menu(self, title: str, actions: list[tuple[str, str]], key: str) -> None:
        action = await self.push_screen_wait(ActionMenu(title, actions))
        if action:
            # Refreshes and cursor motion must not redirect an explicitly opened menu.
            await self.run_action(("", action, (key,)))

    def action_search(self) -> None:
        self.action_pane("tasks")
        self.query_one("#search", Input).focus()

    @on(Input.Changed, "#search")
    def search_changed(self, event: Input.Changed) -> None:
        self.query_text = event.value.strip()
        self.refresh_tasks()

    @on(Input.Submitted, "#search")
    def search_done(self) -> None:
        self.query_one("#tasks").focus()

    def on_key(self, event: Any) -> None:
        # ↓ or Esc leaves the search box for the task list, like Enter.
        if event.key in ("down", "escape") and getattr(self.focused, "id", None) == "search":
            event.stop()
            self.query_one("#tasks").focus()

    def action_help(self) -> None:
        if self.screen.query("HelpPanel"):
            self.action_hide_help_panel()
        else:
            self.action_show_help_panel()

    # ---- task actions ----------------------------------------------------------------------

    def _selected_task(self, *states: str, task_id: str | None = None) -> dict[str, Any] | None:
        key = task_id or self._focused_task()
        if not key:
            self.notify("Select a visible task first", severity="warning")
            return None
        try:
            row = self.bridge.store.get(key)
        except NotFound:
            self.notify(f"{key} no longer exists", severity="warning")
            return None
        if states and row["state"] not in states:
            self.notify(f"{key} is {row['state']}; this needs {' or '.join(states)}",
                        severity="warning")
            return None
        return row

    @contextlib.contextmanager
    def _guard(self) -> Iterator[None]:
        """Show bridge refusals (wrong state, unknown agent, bad config) instead of exiting."""
        try:
            yield
        except (ValueError, KeyError, RuntimeError, OSError) as e:
            self.notify(escape(terminal_safe(redact(str(e), 500))), severity="error", timeout=10)

    def _done(self, message: str) -> None:
        self.notify(message)
        self.refresh_tasks()
        if key := self._focused_task():
            self._select_task(key)

    @work
    async def action_run_task(self, task_id: str | None = None) -> None:
        row = self._selected_task("READY", task_id=task_id)
        if row:
            with self._guard():
                await self.bridge.execute_task(row["id"], wait=False)
                self._done(f"{row['id']} started; closing the TUI pauses its runs")

    @work
    async def action_resume_task(self, task_id: str | None = None) -> None:
        row = self._selected_task("REWORK", "FAILED", "PAUSED", task_id=task_id)
        if row and "resume_task" not in {a for a, _ in self._visible_actions(row)}:
            self.notify("Resume held: inspect recorded state and reconcile external effects or configuration first",
                        severity="warning")
            return
        if row:
            answer = await self.push_screen_wait(Ask(
                f"Resume {row['id']} (optional feedback)", "feedback",
                ["Continue session", "Fresh provider session"], required_text=False))
            if answer is not None:
                with self._guard():
                    await self.bridge.resume_task(row["id"], answer["text"], wait=False,
                                                  fresh_session=answer["choice"] == "Fresh provider session")
                    self._done(f"{row['id']} resumed; closing the TUI pauses its runs")

    @work
    async def action_approve(self, task_id: str | None = None) -> None:
        row = self._selected_task("APPROVED", task_id=task_id)
        if row and await self.push_screen_wait(Confirm(
                f"Approve and close {row['id']}?\n\n{row['spec']['objective'][:300]}")):
            with self._guard():
                self.bridge.human_approve(row["id"])
                self._done(f"{row['id']} approved")

    @work
    async def action_review(self, task_id: str | None = None) -> None:
        row = self._selected_task("REVIEW", task_id=task_id)
        if not row or "review" not in {a for a, _ in self._visible_actions(row)}:
            self.notify("Review unavailable: wait for the active reviewer or resolve configuration first",
                        severity="warning")
            return
        answer = await self.push_screen_wait(Ask(
            f"Review {row['id']} (press p first to read the patch)", "notes",
            ["approve", "rework", "block"], explicit_choice=True))
        if answer:
            with self._guard():
                await self.bridge.review_task(row["id"], answer["choice"], answer["text"])
                self._done(f"{row['id']}: {answer['choice']}")

    @work
    async def action_cancel_task(self, task_id: str | None = None) -> None:
        row = self._selected_task(task_id=task_id)
        if row:
            answer = await self.push_screen_wait(Ask(f"Cancel {row['id']}", "reason"))
            if answer:
                with self._guard():
                    await self.bridge.cancel_task(row["id"], answer["text"])
                    self._done(f"{row['id']} cancelled")

    @work
    async def action_move(self, task_id: str | None = None) -> None:
        row = self._selected_task(task_id=task_id)
        if not row:
            return
        names = [a["agent"] for a in self.bridge.list_agents(logins={})["agents"]
                 if a["write"] and a["agent"] != row.get("agent")]
        if row["state"] not in REBINDABLE or not names:
            self.notify("No alternate writable agent for this task", severity="warning")
            return
        answer = await self.push_screen_wait(Ask(
            f"Move {row['id']} to another agent (starts a new session)", None, names, explicit_choice=True))
        if answer:
            with self._guard():
                self.bridge.reassign_account(row["id"], answer["choice"])
                self._done(f"{row['id']} moved to {answer['choice']}")

    @work
    async def action_patch(self, task_id: str | None = None) -> None:
        row = self._selected_task(task_id=task_id)
        if row:
            attempts = (await self.bridge.task_result(row["id"]))["attempts"]
            changes = (attempts[-1].get("changes") or {}) if attempts else {}
            patch = changes.get("patch") or ""
            note = ""
            if not attempts:
                note = "No recorded attempt or verification; there is no patch evidence."
            elif changes.get("patch_truncated") or (changes.get("files") and not patch):
                note = "Patch is incomplete or unavailable. Inspect changed files before review: " + ", ".join(
                    changes.get("patch_omitted_files") or changes.get("files") or [])
            self.push_screen(PatchView(row["id"], patch, note))

    # ---- account and settings actions ------------------------------------------------------

    def _account_key(self) -> str | None:
        return self._cursor_key("accounts")

    def _account(self, selected: str | None = None) -> str | None:
        key = selected or self._account_key()
        return key if key and ":" not in key else None

    def _human_cmd(self, *args: str) -> None:
        """Run a human-only CLI command in the real terminal (it prompts and logs in there)."""
        with self.suspend():
            subprocess.run(cli_argv(*args), cwd=self.bridge.root, check=False,
                           env=accounts.bridge_child_env(os.environ))
            input("\nPress Enter to return to aok...")
        with self._guard():
            self.bridge.reload_config()  # never replace the owner of active runs
        self.refresh_agents()

    def action_login(self, key: str | None = None) -> None:
        if name := self._account(key):
            self._human_cmd("account-login", name)

    @work
    async def action_add_account(self, key: str | None = None) -> None:
        kind, _, name = (key or self._account_key() or "").partition(":")
        if kind == "codex-switch":
            listing = await asyncio.to_thread(self.bridge.list_accounts)
            home = next((h["codex_home"] for h in listing["codex_switch"]["homes"]
                         if h["name"] == name), None)
            if home is None:
                self.notify("The selected account home is no longer available", severity="warning")
                return
            if await self.push_screen_wait(Confirm(f"Add codex-switch home {name} as a "
                                                   f"machine-wide account?\n\n{home}")):
                self._human_cmd("account-add", name, "--provider", "openai", "--home", home)
            return
        providers = ["openai", "anthropic", "google", "opencode"]
        if kind == "installed" and name in providers:
            providers.insert(0, providers.pop(providers.index(name)))
        answer = await self.push_screen_wait(Ask(
            "New machine-wide account with its own fresh login", "name", providers))
        if answer:
            self._human_cmd("account-add", answer["text"], "--provider", answer["choice"])

    def action_remove_account(self, key: str | None = None) -> None:
        if name := self._account(key):
            self._human_cmd("account-remove", name)

    def action_use_account(self, key: str | None = None) -> None:
        name = self._account(key)
        if not name:
            return
        if self.bridge.orch.accounts[name].provider == "google":
            # agy's account home is a whole HOME; a subshell inside it would lose the user's.
            self.notify(f'In your shell run: eval "$(aok account-use {name})"',
                        timeout=15)
            return
        with self.suspend():
            subprocess.run(cli_argv("account-use", name, "--shell"), cwd=self.bridge.root,
                           check=False)

    def action_clear_account(self, key: str | None = None) -> None:
        if name := self._account(key):
            with self._guard():
                self.bridge.clear_account(name)
                self.refresh_agents()
                self.notify(f"{name} marked available")

    def _settings_body(self) -> Text:
        b = self.bridge
        out = Text()
        out.append(f"Project  {terminal_safe(b.root)}\n", style="bold")
        out.append("Configuration files\n", style="bold")
        try:
            directory = config_dir(b.root)
            if directory == LEGACY_AI_DIR:
                out.append("Migration required: legacy .ai configuration.\n"
                           "Run aok config-migrate, review the preview, then --apply.\n", style="yellow")
                return out
            settings = load_project_settings(b.root)
            for key, (name, description) in CONFIG_FILES.items():
                present = read_project_config_bytes(b.root, name) is not None
                state = "present" if present else ("missing" if key == "settings" else "optional / not configured")
                out.append(f"  {name}  [{state}]\n")
                out.append(f"    {description}\n", style="dim")
            legacy_files = [f"{AI_DIR}/{name}" for name in ("accounts.yaml", "orchestrator.yaml")
                            if read_project_config_bytes(b.root, f"{AI_DIR}/{name}") is not None]
            if legacy_files or (settings is not None and settings.version == 1):
                out.append("Legacy layout (migration input only)\n", style="yellow")
                for name in legacy_files:
                    out.append(f"  {name}  [legacy; read-only]\n")
                out.append("Run aok config-migrate, review the preview, then --apply.\n", style="yellow")
            if settings is None:
                out.append("Project settings missing; defaults are not proof of setup. "
                           "Run aok init to configure the project.\n", style="yellow")
            else:
                out.append("Intended IDE hosts (native discovery unverified)\n", style="bold")
                selected = [f"{host} ({selection.format})" for host, selection in
                            settings.integrations.hosts.items() if selection.enabled]
                out.append("  " + terminal_safe(", ".join(selected) or "none requested") + "\n")
            out.append("Check configuration: k or aok config-check\n"
                       "Check workspace adapters: aok integrations check --project .\n"
                       "Check execution providers: aok health\n", style="dim")
            b.reload_config()
            if b._reload_error is not None:
                out.append("Configuration reload blocked: " + b._reload_error[1] + "\n", style="red")
                out.append("The previous routing below is not current.\n", style="yellow")
        except (ValueError, OSError) as exc:
            out.append("Configuration blocked: " + redact(str(exc), 300) + "\n"
                       "Run aok config-check; review conflicting files before editing.\n", style="red")
            return out
        out.append(f"\nActive routing  {terminal_safe(b.orch.source)}\n", style="bold")
        if b.orch.source.startswith("legacy"):
            out.append("Execution profile not configured; default routing applies.\n", style="yellow")
        out.append(f"Stages   {terminal_safe(' → '.join(b.orch.workflow.stages))}\n")
        for role in b.orch.roles:
            out.append(f"{terminal_safe(role):<9}{terminal_safe(', '.join(b.orch.role(role).agents) or '-')}\n")
        fallback = b.orch.routing.quota_fallback
        out.append(f"Quota fallback  {'on' if fallback.enabled else 'off'}\n")
        out.append("\nEdit settings.yaml: 1 or e\n", style="dim")
        return out

    def action_settings(self) -> None:
        with self._guard():
            self.push_screen(SettingsView(self._settings_body()))

    def action_check_config(self) -> None:
        self._human_cmd("config-check")
        if isinstance(self.screen, SettingsView):
            self.pop_screen()
            self.action_settings()

    def action_edit_config(self, target: str = "settings") -> None:
        with self._guard():
            if config_dir(self.bridge.root) == LEGACY_AI_DIR:
                self.notify("Legacy .ai configuration: run aok config-migrate --apply first",
                            severity="warning")
                return
            if target != "settings":
                self.notify("Legacy configuration: run aok config-migrate --apply first",
                            severity="warning")
                return
            name, _ = CONFIG_FILES[target]
            if read_project_config_bytes(self.bridge.root, name) is None:
                self.notify(f"{name} does not exist. Run aok init.", severity="warning")
                return
            path = self.bridge.root / name
            editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or ("notepad" if os.name == "nt" else "vi")
            arguments = shlex.split(editor, posix=os.name != "nt")
            if os.name == "nt":
                arguments = [a[1:-1] if len(a) >= 2 and a[0] == a[-1] == '"' else a for a in arguments]
            if not arguments:
                raise ValueError("No editor command configured")
            with self.suspend():
                subprocess.run([*arguments, str(path)], cwd=self.bridge.root, check=False)
            self.bridge.reload_config()
            if isinstance(self.screen, SettingsView):
                self.pop_screen()
                self.action_settings()
            self.action_refresh()

    @work
    async def action_quit(self) -> None:
        if self.bridge._runs and not await self.push_screen_wait(Confirm(
                "Quit and pause runs started by this dashboard? They can be resumed.")):
            return
        await self.bridge.shutdown()
        self.exit()

    async def on_unmount(self) -> None:
        # The TUI owns the runs it starts; closing it must park them, not abandon children.
        await self.bridge.shutdown()


def run_tui() -> None:
    try:
        root = find_root()
    except RuntimeError as e:
        sys.exit(f"{e}\nRun aok inside a git project, or aok init <dir>.")
    try:
        directory = config_dir(root)
        settings = load_project_settings(root)
        local = any(read_project_config_bytes(root, f"{directory}/{filename}") is not None
                    for filename in ("accounts.yaml", "orchestrator.yaml"))
    except (ValueError, OSError) as exc:
        sys.exit(f"Configuration blocked: {redact(str(exc), 300)}\n"
                 "Run aok config-check before opening the dashboard.")
    needs_setup = settings is None and not local and directory != LEGACY_AI_DIR
    migration = directory == LEGACY_AI_DIR or local
    missing_profile = settings is not None and settings.version == 2 and settings.orchestration is None
    if needs_setup or migration or missing_profile:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            sys.exit("Workspace setup requires an interactive terminal. "
                     "Run aok init or aok config-migrate --apply explicitly.")
        from .onboarding import run_onboarding
        if not run_onboarding(root, migration=migration,
                              allow_continue=(missing_profile or (migration and directory != LEGACY_AI_DIR and
                                              settings is not None and settings.version == 1)),
                              existing_profile_missing=missing_profile):
            return
    observer = platforms.execution_block_reason() is not None
    bridge = Bridge(root, create=not observer)
    if not observer:
        bridge.recover()
    BridgeApp(bridge).run()
