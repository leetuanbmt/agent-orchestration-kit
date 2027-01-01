"""Human views of the bridge's data, shared by the CLI (in a terminal) and the dashboard.

Each `*_view` turns the exact dict/list the MCP tools return into rich renderables and ends
with the commands for the next step, so the JSON stays the machine contract.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from .accounts import display_name
from .quota import remaining_pct as _remaining

# What a human may have to do, by state; drives the "needs you" filter and the row colours.
ATTENTION = {"APPROVED": "approve", "REVIEW": "review", "PAUSED": "resume or fix account",
             "BLOCKED": "decide", "FAILED": "retry or cancel"}
STYLE = {"DONE": "green", "APPROVED": "bold yellow", "REVIEW": "yellow", "PAUSED": "magenta",
         "BLOCKED": "bold red", "FAILED": "red", "CANCELLED": "dim", "RUNNING": "cyan",
         "VERIFYING": "cyan"}


def quota_text(quota: Any, short: bool = False) -> str:
    left = "" if short else " left"
    if not isinstance(quota, dict):
        return f"{quota:.0f}%{left}" if isinstance(quota, (int, float)) else str(quota)
    parts = []
    for key, label in (("primary", "5h"), ("secondary", "wk" if short else "week")):
        window = quota.get(key)
        if isinstance(window, dict) and window.get("used_percent") is not None:
            # Same rule as routing: a window whose reset time has passed is full again.
            pct = _remaining({key: window}, time.time())
            if pct is not None:
                parts.append(f"{label} {pct:.0f}%{left}")
    return " · ".join(parts) or "UNKNOWN"


def remaining_pct(quota: Any) -> float | None:
    """The tighter of the 5h / week windows, as % left; None when no CLI has reported it."""
    if isinstance(quota, (int, float)):
        return float(quota)
    return _remaining(quota, time.time()) if isinstance(quota, dict) else None


def ago(ts: float | None, now: float | None = None) -> str:
    if not ts:
        return "-"
    s = max(0, int((now or time.time()) - ts))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit} ago"
    return f"{s}s ago"


def _steps(hints: list[str], title: str = "Next:") -> list[RenderableType]:
    if not hints:
        return []
    out = Text(f"\n{title}\n", style="bold")
    for hint in hints:
        out.append(f"  {hint}\n", style="")
    return [out]


def account_rows(listing: dict[str, Any],
                 profiles: bool = True) -> list[tuple[str, tuple[Any, ...]]]:
    """Every account the machine knows about; only rows keyed by a bare name are usable here.

    codex-switch homes can be added; switch profiles hold copied tokens and are never used,
    so `profiles=False` leaves them out."""
    rows: list[tuple[str, tuple[Any, ...]]] = []
    for acc in listing["accounts"]:
        # The stored state only changes after a failed run; a failed login probe outranks it.
        limits = acc.get("limits")
        state = (Text("logged out", style="red") if acc.get("logged_in") is False
                 else Text("over limit", style="yellow")
                 if isinstance(limits, dict) and limits.get("status") == "limited"
                 else acc.get("state", "-"))
        # Keyed by id; shown by name (the Provider column tells a reused name apart).
        rows.append((acc["name"], (display_name(acc["name"]), acc.get("provider", "openai"),
                                   acc["source"],
                                   "yes" if acc.get("logged_in") is True else "no" if acc.get("logged_in") is False else "unknown", state,
                                   quota_text(acc.get("quota")),
                                   acc.get("home") or "(global login)")))
    for home in listing["codex_switch"]["homes"]:
        if not home["configured"]:
            rows.append((f"codex-switch:{home['name']}", (
                home["name"], "openai", "codex-switch home", "yes" if home["logged_in"] else "no",
                Text("not added", style="yellow"), "-", home["codex_home"])))
    for profile in listing["codex_switch"]["profiles"] if profiles else []:
        rows.append((f"codex-profile:{profile['name']}", (
            profile["name"], "openai", "codex-switch profile", "-",
            Text("not usable: copied tokens", style="dim"), "-", "-")))
    for profile in listing.get("claude_switch", {}).get("profiles", []) if profiles else []:
        rows.append((f"claude-switch:{profile['name']}", (
            profile["name"], "anthropic", "claude-switch profile", "-",
            Text("not usable: copied tokens", style="dim"), "-", profile.get("email") or "-")))
    for cli in listing.get("unconfigured", []):
        rows.append((f"installed:{cli['provider']}", (
            "-", cli["provider"], "installed", "-", Text("no account", style="yellow"),
            "-", cli["binary"])))
    return rows


# Below this many columns the table drops Source and Home and shortens the quota.
NARROW = 120


def accounts_view(listing: dict[str, Any], width: int = NARROW,
                  show_all: bool = False) -> Group:
    """Usable accounts only unless `show_all`; rows keyed by a bare name are the accounts."""
    rows = account_rows(listing)
    shown = [(k, c) for k, c in rows if show_all or ":" not in k]
    quotas = {a["name"]: a.get("quota") for a in listing["accounts"]}
    if width < NARROW:
        table = Table("Account", "Provider", "Login", "State", "Quota")
        for key, c in shown:
            table.add_row(c[0], c[1], c[3], c[4],
                          quota_text(quotas[key], short=True) if key in quotas else "-")
    else:
        table = Table("Account", "Provider", "Source", "Logged in", "State", "Quota", "Home")
        for _, c in shown:
            table.add_row(*c)
    hints = [f"aok account-add {h['name']} --provider openai --home {h['codex_home']}"
             for h in listing["codex_switch"]["homes"] if not h["configured"]]
    hints += [cli["hint"] for cli in listing.get("unconfigured", [])]
    hidden = len(rows) - len(shown)
    steps = _steps(hints, "To add an account:")
    gap = "" if steps else "\n"  # the hints already end with a newline
    note = Text(f"{gap}{hidden} more not usable here (switch profiles, homes not added, CLIs "
                "without an account): --all to list them." if hidden else
                f"{gap}switch profiles hold copied tokens: listed only, never used.",
                style="dim")
    note.append(" --json for the full data.")
    return Group(table, *steps, note)


def _amount(value: Any, unit: str) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}%" if unit == "pct" else f"${value:.2f}"


def _when(ts: Any) -> str:
    if not isinstance(ts, (int, float)) or isinstance(ts, bool):
        return "-"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def usage_view(report: dict[str, Any]) -> Group:
    """One row per limit check of each account; accounts without limits show today's spend."""
    table = Table("Account", "Limit", "Used", "Threshold", "Remaining", "Resets", "Source",
                  "Status")
    for acc in report["accounts"]:
        limits = acc.get("limits") or {}
        name = display_name(acc["name"])
        status = limits.get("status", "none")
        if status == "none" or not limits.get("checks"):
            day = (limits.get("spend") or {}).get("day") or {}
            used = (f"${day.get('spent', 0.0) + day.get('reserved', 0.0):.2f} today"
                    if day.get("runs") else "-")
            table.add_row(name, "(none)" if status == "none" else f"({status})", used,
                          "-", "-", "-", "-", "disabled" if status == "disabled" else "-")
            continue
        for check in limits["checks"]:
            unit = check.get("unit", "pct")
            source = check.get("source", "-")
            if status == "disabled":
                mark: Any = Text("disabled", style="dim")
            elif check.get("breached"):
                mark = Text("over", style="red")
            else:
                mark = "ok"
            table.add_row(name, check["limit"], _amount(check.get("used"), unit),
                          _amount(check.get("threshold"), unit),
                          _amount(check.get("remaining"), unit), _when(check.get("resets_at")),
                          Text(source, style="dim") if source == "unavailable" else source, mark)
    note = Text("\nLimits are set by a human in .aok/orchestrator.yaml "
                "(accounts.<name>.limits); --json for the full data.", style="dim")
    return Group(table, note)


def health_view(h: dict[str, Any], width: int = NARROW) -> Group:
    head = Text()
    head.append(" OK " if h["ok"] else " NOT OK ",
                style="bold black on green" if h["ok"] else "bold white on red")
    head.append(f"  {h['project_root']}\n", style="bold")
    orch = h["orchestrator"]
    head.append(f"config {orch['source']} · stages {' → '.join(orch['stages'])}"
                f" · sandbox {h['sandbox']}", style="dim")
    compact = width < NARROW
    adapters = Table("Adapter", *(() if compact else ("Path",)), "Version",
                     title="Adapters", title_justify="left")
    for name, info in h["adapters"].items():
        missing = not info["path"]
        path = Text("not installed", style="red") if missing else info["path"]
        if compact:  # the path is long; show only whether the adapter is installed
            adapters.add_row(name, Text("not installed", style="red") if missing
                             else (info["version"] or "installed"))
        else:
            adapters.add_row(name, path, info["version"] or "-")
    # Problems first (they make the result NOT OK), then warnings; each fix with its cause.
    hints = [f"{entry['message']}: {entry['fix']}"
             for entry in [*h.get("problems", []), *h.get("warnings", [])]]
    quota = Table("Account", "Quota", title="Quota", title_justify="left")
    for name, value in h["quota"].items():
        quota.add_row(name, quota_text(value))
    counts = Text("Tasks  ")
    for state, n in sorted(h["task_counts"].items()):
        counts.append(f"{state} {n}", style=STYLE.get(state, ""))
        counts.append("  ")
    if not h["task_counts"]:
        counts.append("none", style="dim")
    if h["active_tasks"]:
        counts.append(f"\nActive  {', '.join(h['active_tasks'])}", style="cyan")
    return Group(head, Text(""), adapters, quota, counts, *_steps(hints, "To fix:"))


def agents_view(a: dict[str, Any], width: int = NARROW) -> Group:
    head = Text(f"config {a['source']} · stages {' → '.join(a['stages'])}\n", style="dim")
    for role, spec in a["roles"].items():
        head.append(f"{role:<9}", style="bold")
        head.append(f"{', '.join(spec['agents']) or '-'}\n")
    fallback = a["quota_fallback"]
    head.append(f"quota fallback {'on' if fallback['enabled'] else 'off'}", style="dim")
    compact = width < NARROW
    table = Table("Agent", *(() if compact else ("Adapter",)), "Account",
                  *(() if compact else ("Model", "Roles", "Can")), "Status")
    for ag in a["agents"]:
        can = "/".join(c for c in ("read", "write") if ag[c]) + (" +bash" if ag["allow_bash"]
                                                                  else "")
        status = (Text("available", style="green") if ag["available"]
                  else Text(ag["unavailable_reason"] or "unavailable", style="red"))
        table.add_row(ag["agent"], *(() if compact else (ag["adapter"],)), ag["account"] or "-",
                      *(() if compact else (ag["model"] or "-", ", ".join(ag["roles"]) or "-",
                                            can or "-")), status)
    hints = [f"`aok account-list` to see why {ag['agent']} is unavailable"
             for ag in a["agents"] if not ag["available"] and ag["account"]][:1]
    return Group(head, table, *_steps(hints))


def _raw(line: str, style: str = "") -> Text:
    """A line that is never wrapped, truncated or decorated, so it can be copied whole."""
    return Text(line, style=style, no_wrap=True, overflow="ignore")


def config_view(c: dict[str, Any]) -> Group:
    head = Text()
    status = c.get("settings_status")
    migration = status == "MIGRATION_REQUIRED" or any(
        "migration-only" in warning for warning in c.get("deprecated", []))
    if migration:
        head.append(" MIGRATION REQUIRED ", style="bold yellow")
    elif not c["ok"]:
        head.append(" NOT OK ", style="bold white on red")
    elif status == "MISSING":
        head.append(" PROJECT SETTINGS MISSING · defaults apply ", style="bold yellow")
    else:
        head.append(" CONFIG VALID ", style="bold")
    head.append(f"  routing {c['source']}\n", style="bold")
    if c.get("runtime_source"):
        head.append(f"Runtime  {c['runtime_source']}\n", style="dim")
    if c.get("execution_profile_unconfigured"):
        head.append("Execution profile not configured; default routing applies.\n", style="yellow")
    head.append("Configuration validation only; not IDE discovery, provider health or execution readiness.\n",
                style="dim")
    head.append(f"stages {' → '.join(c['stages'])}", style="dim")
    roles = Table("Role", "Agents", title="Roles", title_justify="left")
    for role, agents in c["roles"].items():
        roles.add_row(role, ", ".join(agents) or "-")
    counts = Text(f"Agents    {', '.join(c['agents']) or '-'}\n"
                  f"Accounts  {', '.join(c['accounts']) or '-'}")
    parts: list[RenderableType] = [head, Text(""), roles, counts]
    if c.get("errors"):
        errors = Text("\nErrors\n", style="bold red")
        for e in c["errors"]:
            errors.append(f"  {e}\n", style="red")
        parts.append(errors)
    if c.get("deprecated"):
        move = Text("\nMove\n", style="bold yellow")
        for d in c["deprecated"]:
            move.append(f"  {d}\n", style="yellow")
        move.append("Run `aok config-migrate` to migrate the legacy namespace and split local accounts/roles; "
                    "move workflow.verify_* to .aok/settings.yaml under runtime by hand.\n", style="dim")
        parts.append(move)
    if c.get("warnings"):
        warn = Text("\nWarnings\n", style="bold yellow")
        for w in c["warnings"]:
            warn.append(f"  {w}\n")
        parts.append(warn)
    return Group(*parts)


def migrate_view(m: dict[str, Any]) -> Group:
    if not m["changed"]:
        return Group(Text("Already on the one-owner layout; nothing was written.", style="green"))
    moves = Text("Moves\n", style="bold")
    for i, move in enumerate(m["moves"], 1):
        moves.append(f"  {i}. {move}\n")
    if m["applied"]:
        written = ", ".join(m.get("written", [".aok/accounts.yaml", ".aok/orchestrator.yaml"]))
        removed = ", ".join(m.get("removed", []))
        done = Text(f"\nWrote {written}\n" + (f"Removed {removed}\n" if removed else "") +
                    f"Backup  {m['backup']}\n", style="green")
        return Group(moves, done, *_steps(["aok config-check"]))
    from rich.syntax import Syntax
    parts: list[RenderableType] = [moves]
    for name in (".aok/settings.yaml", ".aok/accounts.yaml", ".aok/orchestrator.yaml"):
        if name not in m:
            continue
        parts.append(Text(f"\n{name}", style="bold underline"))
        parts.append(Syntax(m[name], "yaml", background_color="default", word_wrap=True))
    parts.append(Text("\nNothing written. Comments in orchestrator.yaml are not kept.",
                      style="yellow"))
    parts += _steps(["aok config-migrate --apply  "
                     "(backs up the originals to .aok/backup-<stamp>/)"])
    return Group(*parts)


def config_change_view(c: dict[str, Any]) -> Group:
    import json
    head = Text()
    head.append(f"{c['file']}  ", style="bold")
    head.append(f"{c['key']}\n", style="bold cyan")
    if not c["changed"]:
        head.append(c["note"] + "\n", style="green")
        return Group(head)
    head.append(f"  old  {json.dumps(c['old'], default=str) if c['old'] is not None else '(not set)'}\n")
    head.append("  new  (removed)\n" if c["removed"]
                else f"  new  {json.dumps(c['new'], default=str)}\n")
    parts: list[RenderableType] = [head]
    if c.get("security"):
        parts.append(Text(c["security_note"] + "\n", style="bold yellow"))
    if c.get("comments_note"):
        parts.append(Text(c["comments_note"] + "\n", style="dim"))
    if c["applied"]:
        parts.append(Text(f"Written. Backup  {c['backup'] or '(file was new)'}\n", style="green"))
        return Group(*parts, *_steps(["aok config-check"]))
    parts.append(Text("Nothing was written.", style="yellow"))
    return Group(*parts, *_steps(["repeat the command with --apply  "
                                  "(backs up the file to .aok/backup-<stamp>/)"]))


def account_added_view(a: dict[str, Any]) -> Group:
    head = Text()
    head.append("Account added  ", style="bold green")
    head.append(f"{a['account']}\n", style="bold")
    head.append(f"agent {a['agent']} · home {a['home'] or '-'}\n", style="dim")
    head.append(f"written to {a['file']}\n", style="dim")
    paste = a["paste"]
    parts: list[RenderableType] = [
        head, Text("Add this line under `agents:` in .aok/orchestrator.yaml:\n", style="bold"),
        _raw(paste["agents"])]
    if hint := paste.get("roles.executor"):
        parts.append(Text(f"\nExecutor: {hint}"))
    steps = [a["next"]]
    if a.get("agent_command"):
        parts.append(Text("\nOr let the bridge edit orchestrator.yaml:", style="bold"))
        steps.insert(0, a["agent_command"])
    return Group(*parts, *_steps(steps))


def agent_change_view(c: dict[str, Any]) -> Group:
    import json
    head = Text()
    head.append(f"{c['file']}  ", style="bold")
    head.append(f"{c['action']} agent {c['agent']}\n", style="bold cyan")
    if not c["changed"]:
        head.append(c["note"] + "\n", style="green")
        return Group(head)
    if c.get("spec"):
        head.append(f"  {c['agent']}: {json.dumps(c['spec'])}\n")
    for role, agents in c["roles"].items():
        head.append(f"  roles.{role}: {', '.join(agents)}\n")
    if c.get("default"):
        head.append(f"  roles default: {c['default']}\n")
    parts: list[RenderableType] = [head]
    for w in c.get("warnings") or []:
        parts.append(Text(w + "\n", style="bold yellow"))
    if c.get("pinned_tasks"):
        parts.append(Text("Unfinished tasks pinned to this agent: "
                          + ", ".join(c["pinned_tasks"]) + "\n", style="bold yellow"))
    parts.append(Text(c["comments_note"] + "\n", style="dim"))
    if c["applied"]:
        parts.append(Text(f"Written. Backup  {c['backup'] or '(file was new)'}\n", style="green"))
        return Group(*parts, *_steps(["aok config-check"]))
    parts.append(Text("Nothing was written.", style="yellow"))
    return Group(*parts, *_steps(["repeat the command with --apply  "
                                  "(backs up the file to .aok/backup-<stamp>/)"]))


def _next_for(task: dict[str, Any]) -> str | None:
    tid = task["task_id"]
    match task["state"]:
        case "APPROVED" if task["needs_human_approval"]:
            return f"aok approve {tid}"
        case "REVIEW" if not task["review_pending"]:
            return f"aok result {tid}   then: aok review {tid} --decision …"
        case "PAUSED":
            return f"aok resume {tid}   (after fixing: {task['failure'] or 'see result'})"
        case "FAILED" | "BLOCKED":
            return f"aok result {tid}   (resume or cancel)"
    return None


def projects_view(data: dict[str, Any], now: float | None = None,
                  width: int = NARROW) -> Group | Text:
    """`aok tasks`: one block per project or worktree, newest activity first."""
    if not data["projects"]:
        return Text("No project has tasks yet. Projects appear here once aok has run "
                    "in them (the MCP server, the dashboard or any command).", style="dim")
    compact = width < NARROW
    blocks: list[RenderableType] = []
    for p in data["projects"]:
        head = Text()
        head.append(p["project"] + (" (root missing)" if p.get("root_missing") else ""),
                    style="bold")
        head.append(f"  {p['root']}", style="dim")
        head.append("\n" + " · ".join(f"{n} {s}" for s, n in sorted(p["counts"].items())),
                    style="dim")
        table = Table("", "Task", "State", *(() if compact else ("Agent", "Updated")),
                      expand=True)
        table.add_column("Objective", ratio=1, no_wrap=True, overflow="ellipsis")
        for t in p["tasks"]:
            mark = Text("●", style="bold yellow") if t["state"] in ATTENTION else ""
            cells = (() if compact else (t["agent"] or "-", ago(t["updated_at"], now)))
            table.add_row(mark, t["task_id"], Text(t["state"], style=STYLE.get(t["state"], "")),
                          *cells, (t["objective"].splitlines() or [""])[0])
        blocks += [head, table] if p["tasks"] else [head]
    blocks.append(Text("Details of one: run aok list or result in that project.",
                       style="dim"))
    return Group(*blocks)


def task_list_notice(shown: int, total: int) -> str:
    return f"showing {shown} of {total} tasks (newest first); narrow with --state"


def tasks_view(tasks: list[dict[str, Any]], now: float | None = None,
               project: str | None = None, total: int | None = None,
               width: int = NARROW) -> Group | Text:
    """`project` is the root the tasks belong to: each project (worktree) has its own tasks."""
    head = Text()
    if project:
        head.append(f"project {Path(project).name}", style="bold")
        head.append(f"  {project}", style="dim")
    if total is not None and len(tasks) < total:
        head.append(("\n" if project else "") + task_list_notice(len(tasks), total), style="dim")
    if not tasks:
        head.append(("\n" if project else "") + "No tasks yet. Ask Claude Code for a change; it "
                    "creates them through the bridge.", style="dim")
        return head
    compact = width < NARROW
    table = Table("", "Task", "State", *(() if compact else ("Agent", "Tries", "Updated")),
                  expand=True)
    table.add_column("Objective", ratio=1, no_wrap=True, overflow="ellipsis")
    for t in tasks:
        mark = Text("●", style="bold yellow") if t["state"] in ATTENTION else ""
        cells = (() if compact else (t["agent"] or "-", f"{t['attempts']}/{t['max_attempts']}",
                                     ago(t["updated_at"], now)))
        table.add_row(mark, t["task_id"], Text(t["state"], style=STYLE.get(t["state"], "")),
                      *cells, (t["objective"].splitlines() or [""])[0])
    hints = [hint for t in tasks if (hint := _next_for(t))]
    return Group(*([head] if head else []), table, *_steps(hints, "● needs you:"))


def _provider_mark(row: dict[str, Any]) -> tuple[str, str]:
    if not row["executable"]:
        return "Not installed / untrusted", "yellow"
    status = row["auth_status"]
    return {"AUTHENTICATED": ("Authenticated", "green"),
            "NOT_AUTHENTICATED": ("Not authenticated", "yellow"),
            "UNKNOWN": ("Auth unknown", "yellow")}.get(status, ("Detected", "cyan"))


def provider_view(rows: list[dict[str, Any]]) -> Group:
    table = Table("Provider", "Status", "Source", "Account", title="AI providers",
                  title_justify="left")
    for row in rows:
        mark, color = _provider_mark(row)
        table.add_row(row["label"], Text(mark, style=color), row["source"],
                      row.get("account") or "-")
    return Group(table, Text("Optional providers can be absent. Authentication does not verify live inference.",
                             style="dim"))


def doctor_view(data: dict[str, Any]) -> Group:
    from rich.panel import Panel

    table = Table.grid(expand=True, padding=(0, 2))
    table.add_column(ratio=1)
    table.add_column(justify="right")
    table.add_row("Core runtime", Text(f"Python {data['python']}", style="green"))
    table.add_row("Git", Text("Detected" if data["git"] else "Not installed",
                              style="green" if data["git"] else "yellow"))
    for row in data["runtimes"]:
        mark, color = _provider_mark(row)
        account = row.get("account")
        table.add_row(row["label"] + (f" ({account})" if account else ""), Text(mark, style=color))
    table.add_row("MCP (local stdio)", Text(data["capabilities"]["mcp_stdio"].replace("_", " ").title(),
                                            style="cyan"))
    table.add_row("Execution sandbox", Text(data["verification_backend"] or "Unavailable",
                                             style="green" if data["verification_backend"] else "yellow"))
    summary = Text(f"Host: {data['host']} · {data['mode']}\n", style="bold")
    if data["execution_block_reason"]:
        summary.append(data["execution_block_reason"] + "\n", style="yellow")
    authenticated = sum(row["auth_status"] == "AUTHENTICATED" for row in data["runtimes"])
    summary.append(f"{authenticated}/{len(data['runtimes'])} providers authenticated (optional)\n", style="dim")
    summary.append("Optional tools are not required; detected ≠ verified.\n"
                   "Next: aok provider list · aok provider auth <provider> · aok health", style="dim")
    return Group(Panel(table, title="aok doctor", title_align="left", width=88), summary)


def branch_review_view(data: dict[str, Any]) -> Group:
    """Committed evidence is not semantic approval; terminal users get the decision boundary."""
    head = Text(data["status"], style="bold yellow" if data["status"] == "BLOCKED" else "bold cyan")
    refs = Text(f"\nBase {data['base'][:12]} → Head {data['head'][:12]}\n"
                f"{len(data['files'])} changed file(s) · {len(data['findings'])} finding(s)\n"
                f"Evidence digest: {data['digest']}", style="dim")
    table = Table("Severity", "File / line", "Finding", title="Independent evidence",
                  title_justify="left")
    for row in data["findings"]:
        location = row.get("path") or "-"
        if row.get("line") is not None:
            location += f":{row['line']}"
        table.add_row(Text(row["severity"], style="yellow"), Text(location), Text(row["message"]))
    if not data["findings"]:
        table.add_row("-", "-", "No deterministic findings; semantic review still required.")
    return Group(head, refs, table, Text(data["note"] + " Use --json for the complete packet.", style="dim"))
