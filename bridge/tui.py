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

from . import accounts, install, platforms
from .accounts import display_name
from .config import (AI_DIR, LEGACY_AI_DIR, SETTINGS_FILE, config_dir, find_root,
                     load_project_settings, read_project_config_bytes)
from .render import ATTENTION, STYLE, account_rows, quota_text, remaining_pct
from .service import Bridge, REBINDABLE
from .state import NotFound
from .security import redact

TERMINAL = {"DONE", "CANCELLED", "BLOCKED"}
CURSOR = "❯"
TUI_ATTENTION = {**ATTENTION, "REWORK": "resume after rework"}
CONFIG_FILES = {
    "settings": (SETTINGS_FILE, "Shared runtime policy and IDE integration intent · 1"),
    "orchestration": (f"{AI_DIR}/orchestrator.yaml", "Local agents, roles and workflow · 2"),
    "accounts": (f"{AI_DIR}/accounts.yaml", "Local account references and limits · 3"),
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
        out.append_text(value if isinstance(value, Text) else Text(str(value)))
        out.append("\n")
    acc = next((a for a in listing["accounts"] if a["name"] == key), None)
    if acc is None:  # not usable here; the row says why
        return out
    out.append(f"{'Slots':<12}", style="dim")
    out.append(f"{acc.get('max_concurrency', 1)}\n")
    users = [f"{a['agent']} ({', '.join(a['roles']) or 'no role'})" for a in agents
             if a["account"] == key]
    out.append(f"{'Agents':<12}", style="dim")
    out.append(", ".join(users) or "-")
    out.append("\n")
    if acc.get("last_error"):
        out.append(f"\nLast error: {acc['last_error']}\n", style="red")
    if acc.get("logged_in") is False:
        out.append(f"\nNeeds you: log in  (Enter for actions, or aok "
                   f"account-login {key})\n", style="bold yellow")
    return out


def detail_text(result: dict[str, Any], tries: int) -> Text:
    """`result` is `task_result`, whose `attempts` is the attempt list; `tries` is the budget used."""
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
    if need := TUI_ATTENTION.get(result["state"]):
        out.append(f"\nNeeds you: {need}  (Enter for actions)\n", style="bold yellow")
    if result.get("failure"):
        out.append(f"\n{result['failure']}\n", style="red")
    last = result["attempts"][-1] if result["attempts"] else None
    if not last:
        out.append("\nNo recorded attempt or verification.\n", style="yellow")
    if last:
        verification = last.get("verification") or {}
        out.append(f"\nAttempt {last['n']} ({last['kind']}): {last['outcome'] or 'running'}\n",
                   style="bold")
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
        for violation in verification.get("scope_violations", []):
            out.append(f"  scope: {violation}\n", style="red")
        stat = (last.get("changes") or {}).get("stat")
        if stat:
            out.append("\n" + stat.rstrip() + "\n", style="dim")
    for review in result.get("reviews", [])[-2:]:
        out.append(f"\nReview {review.get('decision')}: {review.get('notes', '')}\n",
                   style="italic")
    return out


def task_actions(row: dict[str, Any]) -> list[tuple[str, str]]:
    """(action, label) a human can take on a task in this state, most likely first."""
    state = row["state"]
    actions = []
    if state == "READY":
        actions.append(("run_task", "Run task"))
    if state in {"REWORK", "FAILED", "PAUSED"}:
        actions.append(("resume_task", "Resume or retry"))
    if state == "APPROVED" and row["needs_human"]:
        actions.append(("approve", "Approve and close"))
    if state == "REVIEW":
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
        self.question = question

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
        self.title_text, self.field, self.choices = title, field, choices
        self.explicit_choice, self.required_text = explicit_choice, required_text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.title_text, markup=False)
            if self.choices:
                yield Select([(c, c) for c in self.choices],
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
        menu.border_title = self.title_text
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
                yield Static(Text(self.note, style="yellow"))
            if self.patch:
                yield Static(Syntax(self.patch, "diff", word_wrap=True))
            elif not self.note:
                yield Static("No recorded patch changes.")
        yield Footer()


class SettingsView(ModalScreen[None]):
    BINDINGS = [Binding("escape,q,s", "app.pop_screen", "Close"),
                Binding("1,e", "app.edit_config('settings')", "Project settings"),
                Binding("2", "app.edit_config('orchestration')", "Orchestration"),
                Binding("3", "app.edit_config('accounts')", "Accounts"),
                Binding("k", "app.check_config", "Check configuration")]

    def __init__(self, body: Any):
        super().__init__()
        self.body = body

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="patch") as box:
            box.border_title = "Settings"
            yield Static(self.body)
        yield Footer()


class BridgeApp(App[None]):
    TITLE = "aok"
    CSS = """
    $hi: #7aa2ff;
    Screen { background: $background; }
    ModalScreen { background: $background 60%; }
    OptionList > .option-list--option-highlighted { background: $hi 40%; color: $text; }
    .panel { border: round $panel-lighten-2; border-title-color: $hi;
             border-title-style: bold; padding: 0 1; background: $background; }
    .panel:focus, .panel:focus-within { border: round $hi; }
    #workspace { height: 1fr; }
    #summary-bar { height: auto; min-height: 1; padding: 0 1; background: $surface; color: $text; }
    #left { width: 3fr; min-width: 38; }
    #left.compact, #detail.compact, #side.compact { width: 1fr; min-width: 0; }
    #needs { height: auto; max-height: 40%; }
    #tasks { height: 1fr; }
    #detail { width: 3fr; min-width: 30; }
    #side { width: 2fr; min-width: 32; }
    #search { border: round $panel-lighten-2; margin-bottom: 0; }
    #search:focus { border: round $hi; }
    #agents { height: auto; max-height: 40%; }
    #accounts { height: 1fr; }
    #quota-row { height: 3; border: round $panel-lighten-2; padding: 0 1; }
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
    Confirm, Ask, ActionMenu, PatchView, SettingsView { align: center middle; }
    .patch { width: 95%; height: 90%; border: round $hi; border-title-color: $hi;
             background: $surface; padding: 0 1; }
    """
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("question_mark", "help", "Keys"),
        Binding("slash", "search", "Search"),
        Binding("f1", "pane('tasks')", "Tasks"),
        Binding("f2", "pane('detail')", "Detail"),
        Binding("f3", "pane('accounts')", "Accounts"),
        Binding("s", "settings", "Settings"),
        Binding("r", "refresh", "Refresh"),
        Binding("g", "run_task", "Run"),
        Binding("t", "resume_task", "Resume"),
        Binding("a", "approve", "Approve"),
        Binding("v", "review", "Review"),
        Binding("p", "patch", "Patch"),
        Binding("m", "move", "Move"),
        Binding("c", "cancel_task", "Cancel"),
        Binding("l", "login", "Login"),
        Binding("u", "use_account", "Shell"),
        Binding("x", "clear_account", "Clear"),
        Binding("n", "add_account", "Add account"),
        Binding("d", "remove_account", "Remove"),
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
        self.active_pane = "tasks"
        self.detail_target: tuple[str, str] | None = None
        self._row_signatures: dict[str, Any] = {}
        self._accounts_busy = False
        self._quota_known = False
        self._account_error: str | None = None
        # Latest listings, kept for the account Detail view without re-probing logins.
        self.accounts_listing: dict[str, Any] = {"accounts": [], "codex_switch": {
            "homes": [], "profiles": []}}
        self.agents_listing: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Static("Workspace · loading tasks…", id="summary-bar", markup=False)
        with Horizontal(id="workspace"):
            with Vertical(id="left"):
                yield Input(placeholder="/ search tasks", id="search")
                yield self._panel(DataTable(id="needs", cursor_type="row", show_header=True),
                                  "Needs you")
                yield self._panel(DataTable(id="tasks", cursor_type="row", show_header=True),
                                  "Tasks")
            with VerticalScroll(id="detail", classes="panel") as detail:
                detail.border_title = "Detail"
                yield Static("Select a task or an account", id="detail-text")
            with Vertical(id="side"):
                yield self._panel(DataTable(id="agents", cursor_type="row", show_header=True),
                                  "Agents")
                yield self._panel(DataTable(id="accounts", cursor_type="row",
                                            show_header=True), "Accounts")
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
            table.add_columns("Task", "State", "Objective")
        self.query_one("#agents", DataTable).add_columns("", "Agent", "Roles")
        self.query_one("#accounts", DataTable).add_columns("", "Account", "State")
        self._layout(self.size.width)
        self.action_refresh()
        self.set_interval(3, self.refresh_tasks)
        self.set_interval(30, self.refresh_agents)

    def _layout(self, width: int) -> None:
        """Keep task, evidence and account panes readable at ordinary terminal widths."""
        self.compact_layout = width < 112
        self.screen_stack[0].set_class(self.compact_layout, "compact")
        self.query_one("#quota", ProgressBar).display = self._quota_known and not self.compact_layout
        for pane, selector in (("tasks", "#left"), ("detail", "#detail"), ("accounts", "#side")):
            widget = self.query_one(selector)
            widget.set_class(self.compact_layout, "compact")
            widget.display = not self.compact_layout or pane == self.active_pane

    def on_resize(self, event: Any) -> None:
        if self.query("#workspace"):
            previous = self.compact_layout
            self._layout(event.size.width)
            if previous != self.compact_layout and self.compact_layout:
                self.action_pane(self.active_pane)

    def action_pane(self, pane: str) -> None:
        self.active_pane = pane
        self._layout(self.size.width)
        target = {"tasks": "#tasks", "detail": "#detail", "accounts": "#accounts"}[pane]
        self.query_one(target).focus()

    # ---- data ------------------------------------------------------------------------------

    def action_refresh(self) -> None:
        self.refresh_tasks()
        self.refresh_agents()

    def _matches(self, t: dict[str, Any]) -> bool:
        q = self.query_text.lower()
        return not q or any(q in str(t[k] or "").lower()
                            for k in ("task_id", "state", "agent", "objective"))

    def _cursor_key(self, name: str) -> str | None:
        table = self.query_one(f"#{name}", DataTable)
        if not table.row_count or not table.is_valid_coordinate(table.cursor_coordinate):
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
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
            self.detail_target = ("task", key)
            self.show_detail(key)
        elif not self.detail_target or self.detail_target[0] == "task":
            self._clear_detail("No task selected. Change or clear the search to continue.")
        self.refresh_bindings()

    @work(exclusive=True, group="tasks")
    async def refresh_tasks(self) -> None:
        b = self.bridge
        try:
            b.reload_config()
            counts = b.store.task_counts()
            rows = b.store.list(limit=200)
            query = self.query_text.strip().upper()
            if re.fullmatch(r"T\d+", query) and not any(t["id"] == query for t in rows):
                with contextlib.suppress(NotFound):
                    rows.append(b.store.get(query))
            tasks = [summary for t in rows if self._matches(summary := b._summary(t))]
            needs = []
            for state in TUI_ATTENTION:
                if count := counts.get(state, 0):
                    needs.extend(b.store.list(state, count))
            needs.sort(key=lambda t: t["created_at"], reverse=True)
            needs = [summary for t in needs if self._matches(summary := b._summary(t))]
        except (ValueError, OSError, RuntimeError, KeyError) as exc:
            self.notify(escape(f"Task refresh failed: {exc}"), severity="error")
            return
        total = sum(counts.values())
        self._fill_tasks("needs", needs)
        self._fill_tasks("tasks", tasks)
        self.query_one("#needs").border_title = f"Needs you ({len(needs)})"
        suffix = f" of {total}" if len(tasks) < total else ""
        self.query_one("#tasks").border_title = f"Tasks ({len(tasks)}{suffix})"
        name = b.root.name
        self.title = f"{name} · {len(needs)} need you" if needs else f"{name} · aok"
        self.query_one("#summary-bar", Static).update(
            f"{name} · {total} tasks · {len(needs)} need you"
            + (" · observer (WSL2 to execute)" if self.observer else "")
            + (" (filtered)" if self.query_text else "")
            + (" · F1 Tasks / F2 Detail / F3 Accounts" if self.compact_layout else " · Enter: actions")
            + (" · account refresh failed" if self._account_error else ""))
        if not self.opened or self.focused is None:
            self.opened = True
            self.query_one("#needs" if needs else "#tasks").focus()
        if self._focus_id() in {"needs", "tasks"}:
            self._select_task(self._focused_task())
        elif self.detail_target and self.detail_target[0] == "task":
            # A task inspected in F2 remains by ID and refreshes as its actual state changes.
            self.show_detail(self.detail_target[1])
        if self.selected and self.query_text and not any(self.selected == t["task_id"] for t in tasks + needs):
            self._select_task(None)

    def _fill_tasks(self, name: str, tasks: list[dict[str, Any]]) -> None:
        table = self.query_one(f"#{name}", DataTable)
        signature = tuple((t["task_id"], t["state"], t["objective"]) for t in tasks)
        if self._row_signatures.get(name) == signature:
            return
        selected = self._cursor_key(name)
        self._row_signatures[name] = signature
        with table.prevent(DataTable.RowHighlighted):
            table.clear()
            for t in tasks:
                state = Text(t["state"], style=STYLE.get(t["state"], ""))
                table.add_row(CURSOR if t["task_id"] == self.selected else "", t["task_id"], state,
                              Text((t["objective"].splitlines() or [""])[0][:80]), key=t["task_id"])
            if selected in {t["task_id"] for t in tasks}:
                table.move_cursor(row=table.get_row_index(selected))

    def refresh_agents(self) -> None:
        if not self._accounts_busy:
            self._accounts_busy = True
            self.refresh_accounts()

    @work(thread=True, exclusive=False, group="accounts")
    def refresh_accounts(self) -> None:
        b = self.bridge
        try:
            listing = b.list_accounts()
            logins = {a["name"]: a.get("logged_in") for a in listing["accounts"]}
            agents = b.list_agents(logins)
            self.call_from_thread(self._account_success, agents, listing)
        except Exception as exc:
            self.call_from_thread(self._account_failure, str(exc))
        finally:
            self.call_from_thread(self._account_finished)

    def _account_finished(self) -> None:
        self._accounts_busy = False

    def _account_failure(self, error: str) -> None:
        self._account_error = error
        self.notify(escape(f"Account refresh failed: {error}"), severity="error", timeout=10)
        self.refresh_tasks()

    def _account_success(self, agents: dict[str, Any], listing: dict[str, Any]) -> None:
        self._account_error = None
        self._fill_agents(agents)
        self._fill_accounts(listing)

    def _fill_agents(self, listing: dict[str, Any]) -> None:
        self.agents_listing = listing["agents"]
        agents = self.query_one("#agents", DataTable)
        selected = self._cursor_key("agents")
        with agents.prevent(DataTable.RowHighlighted):
            agents.clear()
            for a in listing["agents"]:
                dot = Text("●", style="green" if a["available"] else "red")
                agents.add_row(dot, Text(a["agent"]), Text(", ".join(a["roles"]) or "-"), key=a["agent"])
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
            table.add_row(dot, Text(str(label)), shown_state if isinstance(shown_state, Text) else Text(str(shown_state)), key=key)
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
            f"project {self.bridge.root.name} · executor {account or '-'} · "
            f"{quota_text(quota) if pct is not None else 'quota UNKNOWN'}")

    @on(DataTable.RowHighlighted, "#needs, #tasks")
    def task_highlighted(self, event: DataTable.RowHighlighted) -> None:
        # A queued highlight from a prior refresh must not change the current target.
        if event.data_table.has_focus and event.row_key.value == self._focused_task():
            self._select_task(event.row_key.value)

    @on(DataTable.RowHighlighted, "#accounts")
    def account_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table.has_focus and event.row_key.value == self._cursor_key("accounts"):
            self.show_account(event.row_key.value)
            self.refresh_bindings()

    def show_account(self, key: str) -> None:
        self.detail_target = ("account", key)
        self.query_one("#detail").border_title = key.partition(":")[2] or display_name(key)
        self.query_one("#detail-text", Static).update(
            account_detail(self.accounts_listing, self.agents_listing, key))

    def on_descendant_focus(self) -> None:
        # Only the list you are in shows its cursor; the others keep a plain look.
        for table in self.screen.query(DataTable):
            table.show_cursor = table.has_focus
        if self._focus_id() in {"needs", "tasks"}:
            self._select_task(self._focused_task())
        elif self._focus_id() == "accounts" and (key := self._cursor_key("accounts")):
            self.show_account(key)
        self.refresh_bindings()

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
        detail.border_title = f"{task_id} · {result['state']}"
        self.query_one("#detail-text", Static).update(detail_text(result, tries))

    # ---- keys that fit the focused row -----------------------------------------------------

    def _focus_id(self) -> str | None:
        return self.focused.id if self.focused else None

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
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
            return action in {a for a, _ in task_actions(row)}
        if action in self.ACCOUNT_ACTIONS:
            key = pinned or self._account_key()
            return (pinned is not None or self._focus_id() == "accounts") and key is not None and ":" not in key
        if action == "add_account":
            return pinned is not None or self._focus_id() == "accounts"
        return True

    @on(DataTable.RowSelected, "#needs, #tasks, #accounts")
    async def row_selected(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value
        if not key:
            return
        if event.data_table.id == "accounts":
            if self.observer:
                self.show_account(key)
                self.action_pane("detail")
                return
            title, actions = key.partition(":")[-1] or key, account_actions(key)
        else:
            self._select_task(key)
            title, actions = key, task_actions(self.bridge.store.get(key))
            if self.observer:
                actions = [(a, label) for a, label in actions if a == "patch"]
        self._open_menu(title, actions, key)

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
            self.notify(escape(str(e)), severity="error", timeout=10)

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
        if row:
            answer = await self.push_screen_wait(Ask(
                f"Resume {row['id']} (optional feedback)", "feedback", required_text=False))
            if answer is not None:
                with self._guard():
                    await self.bridge.resume_task(row["id"], answer["text"], wait=False)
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
        if not row:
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
        out.append(f"Project  {b.root}\n", style="bold")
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
            if settings is None:
                out.append("Project settings missing; defaults are not proof of setup. "
                           "Run aok init to configure the project.\n", style="yellow")
            else:
                out.append("Intended IDE hosts (native discovery unverified)\n", style="bold")
                selected = [f"{host} ({selection.format})" for host, selection in
                            settings.integrations.hosts.items() if selection.enabled]
                out.append("  " + (", ".join(selected) or "none requested") + "\n")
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
        out.append(f"\nActive routing  {b.orch.source}\n", style="bold")
        if b.orch.source.startswith("legacy"):
            out.append("Execution profile not configured; default routing applies.\n", style="yellow")
        out.append(f"Stages   {' → '.join(b.orch.workflow.stages)}\n")
        for role in b.orch.roles:
            out.append(f"{role:<9}{', '.join(b.orch.role(role).agents) or '-'}\n")
        fallback = b.orch.routing.quota_fallback
        out.append(f"Quota fallback  {'on' if fallback.enabled else 'off'}\n")
        out.append("\nEdit an existing file: 1 settings · 2 orchestration · 3 accounts\n", style="dim")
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
            name, _ = CONFIG_FILES[target]
            if read_project_config_bytes(self.bridge.root, name) is None:
                command = ("aok init" if target == "settings" else
                           "aok config-init to choose an example")
                self.notify(f"{name} does not exist. Run {command}.", severity="warning")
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
        if config_dir(root) == LEGACY_AI_DIR:
            sys.exit("Legacy .ai configuration detected. Run aok config-migrate to preview, "
                     "then aok config-migrate --apply.")
        settings = load_project_settings(root)
        local = any(read_project_config_bytes(root, name) is not None
                    for name, _ in list(CONFIG_FILES.values())[1:])
    except (ValueError, OSError) as exc:
        sys.exit(f"Configuration blocked: {redact(str(exc), 300)}\n"
                 "Run aok config-check before opening the dashboard.")
    if settings is None and not local:
        answer = input(f"Project settings missing in {root}. Configure aok here? [y/N] ")
        if answer.strip().lower() != "y":
            return
        from .cli import _server_entry
        for name in install.install(root, server=_server_entry()):
            print("updated", name)
    elif settings is None:
        print("Local orchestration/accounts found, but project settings are missing. "
              "Defaults apply; run aok init to complete setup.")
    observer = platforms.execution_block_reason() is not None
    bridge = Bridge(root, create=not observer)
    if not observer:
        bridge.recover()
    BridgeApp(bridge).run()
