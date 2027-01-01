"""Human-owned, local project setup. No mutation until the final Apply action."""
from __future__ import annotations

import re
from argparse import Namespace
from pathlib import Path

from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.binding import Binding
from textual.widgets import Button, Input, Select, Static

from .config import AI_DIR, LEGACY_AI_DIR, SETTINGS_FILE, read_project_config_bytes
from .render import terminal_safe
from .security import redact


PROVIDER_LABELS = {
    "openai": "Codex (OpenAI)",
    "anthropic": "Claude Code (Anthropic)",
    "google": "Antigravity (Google; read only)",
    "opencode": "OpenCode (read only)",
}
_CONFIG_PATHS = (
    SETTINGS_FILE, ".ai/config.json",
    *(f"{directory}/{name}" for directory in (AI_DIR, LEGACY_AI_DIR)
      for name in ("accounts.yaml", "orchestrator.yaml")),
)


def configuration_snapshot(root: Path) -> dict[str, bytes | None]:
    return {name: read_project_config_bytes(root, name) for name in _CONFIG_PATHS}


class OnboardingApp(App[bool]):
    """Keyboard/mouse setup; True opens the dashboard, False leaves the project alone."""

    TITLE = "AOK · Workspace setup"
    BINDINGS = [Binding("escape", "back_or_cancel", "Back / Cancel", show=False)]
    CSS = """
    Screen { align: center middle; background: $surface; }
    #workspace { width: 76; max-width: 100%; height: 100%; padding: 0 2; }
    #title { text-style: bold; color: $accent; height: 1; }
    #root { color: $text-muted; height: auto; }
    #panel { height: auto; }
    #step { text-style: bold; height: auto; }
    #description { height: auto; }
    #notice { color: $warning; height: auto; }
    Button { width: auto; min-width: 10; margin: 0 1 0 0; }
    .row { height: auto; }
    #welcome-options { height: auto; margin: 1 0; }
    .menu-row { height: auto; }
    .menu-option { border: none; height: 1; width: 29; padding: 0 1;
                   content-align: left middle; text-align: left; background: transparent; color: $text;
                   text-style: none; }
    .menu-option:focus { background: $accent; color: $background; text-style: bold; }
    .menu-option:hover { background: $boost; }
    .menu-option:focus:hover { background: $accent; color: $background; }
    .menu-option.-primary { text-style: bold; }
    .menu-help { width: 1fr; height: auto; color: $text-muted; }
    #keyboard-help { color: $text-muted; height: auto; }
    .label { color: $text-muted; height: 1; }
    Select, Input { margin-bottom: 0; }
    """

    def __init__(self, root: Path, *, migration: bool = False, allow_continue: bool = False,
                 existing_profile_missing: bool = False):
        super().__init__()
        self.root = root
        self.migration = migration
        self.allow_continue = allow_continue
        self.existing_profile_missing = existing_profile_missing
        self.step = "menu"
        self.mode = "inherited"
        self.provider = "openai"
        self.login: str | None = None
        self.account_name: str | None = None
        self.home: str | None = None
        self.snapshot: dict[str, bytes | None] = {}
        self.logins: dict = {}
        self.migration_preview: dict = {}
        self.plan = None

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="workspace"):
            yield Static("AOK / WORKSPACE SETUP", id="title", markup=False)
            yield Static(terminal_safe(str(self.root)), id="root", markup=False)
            yield Static("", id="step", markup=False)
            yield Static("", id="description", markup=False)
            yield Static("", id="notice", markup=False)
            yield Vertical(id="panel")
            yield Static("Tab / Shift+Tab: navigate   Enter: select   Esc: back",
                         id="keyboard-help", markup=False)

    async def on_mount(self) -> None:
        await self.show_menu()

    async def page(self, step: str, title: str, description: str, *widgets) -> None:
        self.step = step
        self.query_one("#step", Static).update(title)
        self.query_one("#description", Static).update(description)
        self.query_one("#notice", Static).update("")
        panel = self.query_one("#panel")
        await panel.remove_children()
        await panel.mount(*widgets)
        self.query_one("#workspace").scroll_home(animate=False)
        if control := next(iter(panel.query("Select, Button, Input")), None):
            control.focus()

    def notice(self, error: str) -> None:
        notice = self.query_one("#notice", Static)
        notice.update(terminal_safe(redact(error, 600)))
        notice.scroll_visible(animate=False)

    @staticmethod
    def actions(*buttons: Button) -> Horizontal:
        return Horizontal(*buttons, classes="row")

    @staticmethod
    def menu_option(button: Button, help_text: str) -> Horizontal:
        button.add_class("menu-option")
        return Horizontal(button, Static(help_text, classes="menu-help", markup=False),
                          classes="menu-row")

    async def show_menu(self) -> None:
        if self.migration:
            title = "Existing configuration"
            description = ("Review the older layout before moving to .aok/settings.yaml. "
                           "Migration keeps a private backup and never starts an agent.")
            primary = Button("Review migration", id="migrate", variant="primary")
        elif self.existing_profile_missing:
            title = "Configure provider profile"
            description = ("The project already has settings and no explicit provider profile. "
                           "Choose an account or keep default routing. Existing policies will be preserved.")
            primary = Button("Configure profile", id="initialize", variant="primary")
        else:
            title = "Set up your workspace"
            description = ("This Git project has no AOK configuration. Choose how to start. "
                           "Nothing is written until you review and apply.")
            primary = Button("Initialize", id="initialize", variant="primary")
        primary_help = ("Preview migration; keep private backup." if self.migration else
                        "Choose provider, account and review.")
        controls = [
            self.menu_option(primary, primary_help),
            self.menu_option(Button("Inspect only", id="inspect"), "View workspace files without writing."),
            self.menu_option(Button("Setup guide", id="guide"), "Learn how setup and sign-in work."),
            self.menu_option(Button("Cancel", id="cancel"), "Leave the workspace unchanged."),
        ]
        if self.allow_continue:
            controls.append(self.menu_option(Button("Open existing dashboard", id="continue"),
                                             "Keep current routing; configure later."))
        await self.page("menu", title, description, Vertical(*controls, id="welcome-options"))

    async def show_guide(self) -> None:
        await self.page("guide", "Setup guide", "1. Pick a provider and account source.\n"
                        "2. Review the workspace configuration.\n"
                        "3. Apply only if you agree. Credentials stay outside the project.\n"
                        "4. Use aok provider install / auth / health when ready.\n"
                        "Authentication and installation are separate user actions.",
                        self.actions(Button("Back", id="back", variant="primary"),
                                     Button("Cancel", id="cancel")))

    async def show_inspect(self) -> None:
        present = [name for name, contents in configuration_snapshot(self.root).items()
                   if contents is not None]
        await self.page("inspect", "Read-only workspace inspection",
                        "Configuration files:\n" + ("\n".join(present) if present else "None") +
                        "\n\nThis inspection does not initialize the project, open accounts, "
                        "or write local state.",
                        self.actions(Button("Back", id="back", variant="primary"),
                                     Button("Cancel", id="cancel")))

    async def show_sources(self) -> None:
        from .project_settings import onboarding_registry
        self.logins = onboarding_registry()
        await self.page("sources", "Choose an account source",
                        "Providers authenticate through their official tools. "
                        "AOK configures references; it does not ask for or store tokens here.",
                        self.actions(Button("Existing provider sign-in", id="inherited", variant="primary")),
                        self.actions(Button(f"Registered machine login ({len(self.logins)})", id="registry",
                                            disabled=not self.logins)),
                        self.actions(Button("Project-specific account", id="project")),
                        self.actions(Button("Back", id="back"), Button("Cancel", id="cancel")))

    async def show_provider(self) -> None:
        widgets = [
            Static("Provider", classes="label"),
            Select([(label, provider) for provider, label in PROVIDER_LABELS.items()],
                   value=self.provider, allow_blank=False, id="provider"),
        ]
        if self.mode == "project":
            widgets.extend([
                Static("Account name", classes="label"),
                Input(value=self.account_name or "", placeholder="e.g. project-codex", id="account-name"),
                Static("Existing auth directory (leave blank for fresh private home)", classes="label"),
                Input(value=self.home or "", placeholder="Optional absolute path or ~/…", id="account-home"),
            ])
        await self.page("provider", "Provider and account", "Antigravity / OpenCode plan and review; Codex executes.",
                        *widgets, self.actions(Button("Review", id="review", variant="primary"),
                                               Button("Back", id="back"), Button("Cancel", id="cancel")))

    async def show_registry(self) -> None:
        options = [(f"{name} · {PROVIDER_LABELS.get(entry.get('provider'), 'Unknown provider')}", name)
                   for name, entry in sorted(self.logins.items())
                   if isinstance(entry, dict) and entry.get("provider") in PROVIDER_LABELS]
        if not options:
            await self.show_sources()
            self.notice("No supported registered machine login. Pick another account source.")
            return
        await self.page("registry", "Registered machine login",
                        "Select a machine account by name. Its authentication stays in its existing home.",
                        Select(options, value=options[0][1], allow_blank=False, id="login"),
                        self.actions(Button("Review", id="review", variant="primary"),
                                     Button("Back", id="back"), Button("Cancel", id="cancel")))

    async def show_review(self) -> None:
        from .project_settings import plan_onboarding
        self.plan = plan_onboarding(self.root, self.mode, self.provider, self.login,
                                    self.account_name if self.mode == "project" else None,
                                    self.home if self.mode == "project" else None)
        self.snapshot = self.plan.originals
        if self.logins != self.plan.registry_before:
            raise ValueError("Machine accounts changed; go back and choose again.")
        binding = (f"{self.plan.selected_name} → {self.plan.login_reference}"
                   if self.plan.login_reference else f"{self.plan.selected_name} (provider sign-in)")
        home_action = ("Create fresh private auth home after Apply" if self.plan.fresh_home else
                       "Keep existing provider authentication outside the project")
        executor = ("Codex" if self.provider in ("google", "opencode") else PROVIDER_LABELS[self.provider])
        permission = ("Apply opts into scoped writes; Bash disabled.\n"
                      if self.provider == "anthropic" else "")
        await self.page("review", "Review before writing",
                        f"Provider: {PROVIDER_LABELS[self.provider]}\n"
                        f"Account: {binding}\nExecutor: {executor} ({self.plan.executor_account})\n"
                        f"{permission}{home_action}.\n" +
                        ("Update only: .aok/settings.yaml.\n" if self.existing_profile_missing else
                         "Write: .aok/settings.yaml + selected IDE setup files.\n") +
                        "No credentials in tracked settings; no authentication or agent run.\n"
                        "Apply saves config and opens the dashboard.",
                        self.actions(Button("Apply setup", id="apply", variant="success"),
                                     Button("Back", id="back"), Button("Cancel", id="cancel")))
        self.query_one("#back", Button).focus()  # no accidental Enter applies changes

    async def show_migration(self) -> None:
        from .cli import _config_migrate
        from .project_settings import onboarding_registry
        self.snapshot = configuration_snapshot(self.root)
        self.logins = onboarding_registry()
        self.migration_preview = _config_migrate(Namespace(apply=False))
        changes = self.migration_preview.get("moves", [])
        await self.page("migration", "Review migration",
                        "Consolidate configuration in .aok/settings.yaml.\n"
                        "A private backup is kept before retiring legacy settings.\n"
                        + terminal_safe("\n".join(changes)) +
                        "\nNo credentials are displayed. Review tracked settings before committing.",
                        self.actions(Button("Apply migration", id="apply", variant="success"),
                                     Button("Back", id="back"), Button("Cancel", id="cancel")))
        self.query_one("#back", Button).focus()

    def read_selected(self) -> None:
        if self.step == "registry":
            self.login = str(self.query_one("#login", Select).value)
            self.provider = self.logins[self.login]["provider"]
            return
        self.provider = str(self.query_one("#provider", Select).value)
        self.login = None
        if self.mode == "project":
            self.account_name = self.query_one("#account-name", Input).value.strip()
            raw = self.query_one("#account-home", Input).value.strip()
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", self.account_name):
                raise ValueError("Account name requires 1–32 lowercase letters, digits, _ or -.")
            if self.provider == "opencode":
                raise ValueError("OpenCode only supports the global provider sign-in. Select that source.")
            if not raw:
                self.home = None
                return
            if not Path(raw).expanduser().is_absolute():
                raise ValueError("Enter an absolute provider auth directory or leave blank for a new private home.")
            resolved = Path(raw).expanduser().resolve()
            if resolved == self.root or self.root in resolved.parents:
                raise ValueError("Authentication directory must be outside this project.")
            if not resolved.is_dir():
                raise ValueError("The existing provider auth directory must be a directory.")
            self.home = str(resolved)

    async def action_back_or_cancel(self) -> None:
        if self.step == "menu":
            self.exit(False)
        else:
            await self.action_back()

    async def action_back(self) -> None:
        if self.step in ("provider", "registry"):
            await self.show_sources()
        elif self.step == "review":
            await (self.show_registry() if self.mode == "registry" else self.show_provider())
        else:
            await self.show_menu()

    @on(Button.Pressed)
    async def handle_button(self, event: Button.Pressed) -> None:
        event.stop()
        name = event.button.id
        try:
            if name == "cancel":
                self.exit(False)
            elif name == "continue":
                self.exit(True)
            elif name == "guide":
                await self.show_guide()
            elif name == "inspect":
                await self.show_inspect()
            elif name == "initialize":
                await self.show_sources()
            elif name == "migrate":
                await self.show_migration()
            elif name in ("inherited", "registry", "project"):
                self.mode = name
                await (self.show_registry() if name == "registry" else self.show_provider())
            elif name == "review":
                self.read_selected()
                await self.show_review()
            elif name == "back":
                await self.action_back()
            elif name == "apply":
                if configuration_snapshot(self.root) != self.snapshot:
                    raise ValueError("Configuration changed during review. Go back and inspect again.")
                if self.step == "migration":
                    from .cli import _config_migrate
                    from .project_settings import onboarding_registry
                    if onboarding_registry() != self.logins:
                        raise ValueError("Registered accounts changed during migration review. Inspect again.")
                    _config_migrate(Namespace(apply=True))
                else:
                    from .project_settings import apply_onboarding, onboarding_registry
                    if onboarding_registry() != self.logins:
                        raise ValueError("Registered accounts changed. Go back and select again.")
                    apply_onboarding(self.root, self.mode, self.provider, login=self.login,
                                     account_name=self.account_name if self.mode == "project" else None,
                                     home=self.home if self.mode == "project" else None, expected_plan=self.plan)
                self.exit(True)
        except (ValueError, OSError, RuntimeError, SystemExit) as exc:
            self.notice(str(exc) or "Setup failed. Review settings and retry.")


def run_onboarding(root: Path, *, migration: bool = False, allow_continue: bool = False,
                   existing_profile_missing: bool = False) -> bool:
    return bool(OnboardingApp(root, migration=migration, allow_continue=allow_continue,
                              existing_profile_missing=existing_profile_missing).run())
