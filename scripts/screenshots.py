"""Regenerate the README screenshots from an end-to-end run on dummy data.

Run it with the Python of an installed aok, so the installed build is what gets shown:

    "$(uv tool dir)/agent-orchestration-kit/bin/python" scripts/screenshots.py docs/images

Everything happens under a fresh private temporary directory: a fresh HOME, the kit's fake agent CLIs as
the only agents on PATH and an invented project, accounts and tasks. Nothing from the machine
running it (real logins, switcher profiles, user paths) can appear in the images.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parent.parent
DEMO = Path("/tmp/agent-bridge-demo")
HOME, BIN, ROOT = DEMO / "home", DEMO / "bin", DEMO / "acme-api"
SIZE = (140, 36)

CONFIG = f"""version: 1
accounts:
  work:     {{provider: openai, home: {HOME}/.agent-bridge/homes/work}}
  personal: {{provider: openai, home: {HOME}/.agent-bridge/homes/personal}}
agents:
  codex-work:     {{adapter: codex-cli, account: work}}
  codex-personal: {{adapter: codex-cli, account: personal}}
  agy-studio:     {{adapter: agy-cli, account: studio, model: gemini-flash}}
  claude:         {{adapter: client}}
roles:
  planner: agy-studio
  executor: {{agents: [codex-work, codex-personal]}}
  reviewer: claude
workflow: {{stages: [plan, execute, test, review]}}
"""
CHECK = ("python3 -c \"import pathlib,sys; "
         "sys.exit(0 if '{text}' in pathlib.Path('{path}').read_text() else 1)\"")
# (objective, file the fake executor writes, extra spec fields, fake scenario, what follows)
TASKS = [
    ("Add rate limiting to the /login endpoint", "src/auth/limits.py", {"risk_level": "high"},
     "ok", "approve"),
    ("Paginate GET /orders (page, per_page)", "src/orders/api.py", {}, "ok", None),
    ("Fix the timezone in invoice due dates", "src/billing/dates.py", {}, "ok", "approve"),
    ("Cache product lookups for 60 seconds", "src/catalog/cache.py", {}, "quota", None),
    ("Rename the legacy CSV exporter", "src/export/csv.py", {}, "ok", "cancel"),
]


AGENT_BRIDGE = str(Path(sys.executable).parent / "aok")  # the installed build's CLI


def sh(*argv: str, **env: str) -> str:
    if argv[0] == "aok":
        argv = (AGENT_BRIDGE, *argv[1:])
    out = subprocess.run(argv, cwd=ROOT, env={**os.environ, **env}, capture_output=True,
                         text=True, check=False)
    if out.returncode != 0:
        sys.exit(f"{' '.join(argv)} failed ({out.returncode}):\n{out.stderr}{out.stdout}")
    return out.stdout


def setup() -> None:
    # Refuse to overwrite another demo or reuse a real HOME.
    BIN.mkdir(parents=True, exist_ok=False)
    for name in ("codex", "claude", "agy", "opencode"):  # fakes copied: no kit path in images
        shutil.copy2(KIT / "tests" / "fakes" / name, BIN / name)
    # No ambient provider/CI credentials, real logins, or user project config.
    # Keep the installed Python and system Git, not arbitrary PATH agents.
    os.environ.clear()
    os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME),
                      AGENT_BRIDGE_HOME=str(HOME / ".agent-bridge"),
                      PATH=f"{BIN}:{Path(sys.executable).parent}:/usr/bin:/bin:/usr/local/bin",
                      FAKE_CODEX_DIR=str(DEMO / "fake"), FAKE_CLAUDE_DIR=str(DEMO / "fake-claude"),
                      FAKE_AGY_DIR=str(DEMO / "fake-agy"), FAKE_OPENCODE_DIR=str(DEMO / "fake-oc"),
                      COLUMNS=str(SIZE[0]), LANG="C.UTF-8", TERM="xterm-256color")
    for name in ("fake", "fake-claude", "fake-agy", "fake-oc"):
        (DEMO / name).mkdir()
    homes = HOME / ".agent-bridge" / "homes"
    for name, used in (("work", (38, 12)), ("personal", (91, 64))):
        (homes / name / "sessions").mkdir(parents=True)
        (homes / name / "auth.json").write_text("{}")  # the fake codex only checks it exists
        limits = {"primary": {"used_percent": used[0], "window_minutes": 300,
                              "resets_at": time.time() + 3600},
                  "secondary": {"used_percent": used[1], "window_minutes": 10080,
                                "resets_at": time.time() + 86400}}
        (homes / name / "sessions" / "rollout-demo.jsonl").write_text(json.dumps(
            {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": limits}}))
    (homes / "studio").mkdir()
    (HOME / ".agent-bridge" / "accounts.json").write_text(json.dumps(
        {"studio": {"provider": "google", "home": str(homes / "studio")}}))
    for part in ("auth", "orders", "billing", "catalog", "export"):
        (ROOT / "src" / part).mkdir(parents=True)
        (ROOT / "src" / part / "__init__.py").write_text("")
    subprocess.run(["git", "init", "-q", str(ROOT)], check=True)
    sh("aok", "init", ".")
    (ROOT / ".aok" / "orchestrator.yaml").write_text(CONFIG)
    # Restricted CI/demo hosts can lack Landlock/Seatbelt. Only this disposable
    # fixture opts out; never use it as evidence of sandbox confinement.
    from bridge import sandbox
    if sandbox.backend() is None:
        cfg_path = ROOT / ".aok" / "settings.yaml"
        cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {"version": 1}
        cfg.setdefault("runtime", {})["verify_sandbox"] = "none"
        cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    subprocess.run(["git", "-C", str(ROOT), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(ROOT), "-c", "user.name=demo", "-c",
                    "user.email=demo@example.com", "commit", "-qm", "init"], check=True)


def run_tasks() -> None:
    for objective, path, extra, scenario, then in TASKS:
        spec = {"objective": objective, "allowed_paths": ["src/**"],
                "acceptance_criteria": [f"{path} defines the change"],
                "verification_commands": [CHECK.format(text="def ", path=path)], **extra}
        spec_file = DEMO / "spec.json"
        spec_file.write_text(json.dumps(spec))
        task = json.loads(sh("aok", "create", str(spec_file)))["task_id"]
        if then == "cancel":
            sh("aok", "cancel", task, "--reason", "superseded by the new exporter")
            continue
        sh("aok", "execute", task, FAKE_CODEX_SCENARIO=scenario,
           FAKE_CODEX_WRITE=f"{path}=def handler():\n    return 'ok'\n")
        if then == "approve":
            sh("aok", "review", task, "--decision", "approve", "--notes",
               "criteria met, checks pass")


async def shoot_dashboard(out: Path) -> None:
    from bridge.service import Bridge
    from bridge.tui import BridgeApp

    app = BridgeApp(Bridge(ROOT))
    async with app.run_test(size=SIZE) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause(0.5)
        needs = app.query_one("#needs")
        needs.focus()
        needs.move_cursor(row=1)  # the task waiting in REVIEW
        await app.workers.wait_for_complete()
        await pilot.pause(2)  # the quota bar animates to its value
        app.save_screenshot(str(out / "dashboard.svg"))
        await pilot.press("enter")
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "dashboard-actions.svg"))
        await pilot.press("escape")
        accounts = app.query_one("#accounts")
        accounts.focus()
        accounts.move_cursor(row=accounts.get_row_index("work"))  # the account out of quota
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "dashboard-account.svg"))
        await pilot.resize_terminal(80, 24)
        await pilot.press("f1")
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "dashboard-compact.svg"))
        await pilot.press("f2")
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "dashboard-evidence.svg"))
        await pilot.press("f4")
        await app.workers.wait_for_complete()
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "dashboard-projects.svg"))
        await pilot.press("escape", "f5")
        await app.workers.wait_for_complete()
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "dashboard-providers.svg"))
        await pilot.press("escape", "s")
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "tui-project-settings.svg"))


def shoot_cli(out: Path) -> None:
    from rich.console import Console

    from bridge import render
    listing = json.loads(sh("aok", "list", "--json"))
    pending = next(t["task_id"] for t in listing if t["state"] == "REVIEW")
    for name, argv, view in (("cli-list", ["list"], render.tasks_view),
                             ("cli-status", ["status", pending], render.status_view),
                             ("cli-result", ["result", pending], render.result_view),
                             ("cli-accounts", ["account-list"], render.accounts_view),
                             ("cli-doctor", ["doctor"], render.doctor_view),
                             ("cli-provider", ["provider", "list"], render.provider_view),
                             ("cli-provider-health", ["provider", "health"], render.provider_view)):
        width = 88 if name.startswith(("cli-doctor", "cli-provider", "cli-result", "cli-status")) else SIZE[0]
        with open(os.devnull, "w") as stream:
            console = Console(record=True, width=width, file=stream, force_terminal=True,
                              color_system="truecolor")
            console.print(f"$ aok {' '.join(argv)}", style="bold")
            # The installed CLI prints JSON through a pipe; the same real view receives
            # that exact data, with the same terminal width as an interactive invocation.
            console.print(view(json.loads(sh("aok", *argv, "--json")), width=width))
            console.save_svg(str(out / f"{name}.svg"), title=f"aok {' '.join(argv)}")


def shoot_web(out: Path, node: str, browser_env: dict[str, str]) -> None:
    proc = subprocess.Popen([AGENT_BRIDGE, "web", "--port", "0"], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline().strip()
        if not line.startswith("aok web: http://127.0.0.1:"):
            raise RuntimeError("demo Web server could not start: " + line)
        subprocess.run([node, str(KIT / "scripts" / "screenshots_web.cjs"),
                        line.split("web: ", 1)[1], str(out)],
                       env={**os.environ, **browser_env}, check=True, timeout=90)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()


def main() -> None:
    global DEMO, HOME, BIN, ROOT, CONFIG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", default="docs/images")
    parser.add_argument("--web", action="store_true", help="also capture actual Chromium dashboard")
    args = parser.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    node = shutil.which("node")
    browser_env = {k: v for k, v in os.environ.items()
                   if k in {"NODE_PATH", "NODE_OPTIONS", "PLAYWRIGHT_BROWSERS_PATH"}}
    if args.web and not node:
        raise RuntimeError("Node and Playwright are required for --web")
    with tempfile.TemporaryDirectory(prefix="aok-demo-") as tmp:
        previous = DEMO
        DEMO = Path(tmp)
        HOME, BIN, ROOT = DEMO / "home", DEMO / "bin", DEMO / "acme-api"
        CONFIG = CONFIG.replace(str(previous), str(DEMO))
        setup()
        run_tasks()
        asyncio.run(shoot_dashboard(out))
        shoot_cli(out)
        if args.web:
            shoot_web(out, node, browser_env)
    print("\n".join(sorted(p.name for p in out.glob("*.svg"))))


if __name__ == "__main__":
    main()
