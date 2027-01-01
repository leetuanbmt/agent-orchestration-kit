"""Project integration intent; runtime configuration and credentials live elsewhere."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Host = Literal["claude", "codex", "antigravity", "opencode", "generic"]
Mode = Literal["workspace", "plugin"]
HOSTS = ("claude", "codex", "antigravity", "opencode", "generic")
PLUGIN_HOSTS = ("claude", "codex", "antigravity")


class HostSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    enabled: bool = True
    format: Mode = "workspace"


class IntegrationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    # Historical init creates the Claude workspace integration. An explicit hosts
    # mapping is authoritative instead, so omitted hosts are disabled.
    hosts: dict[Host, HostSelection] = Field(
        default_factory=lambda: {"claude": HostSelection()}
    )

    @model_validator(mode="after")
    def supported_formats(self) -> IntegrationSettings:
        for host, selection in self.hosts.items():
            if selection.format == "plugin" and host not in PLUGIN_HOSTS:
                raise ValueError(f"{host} does not support plugin format")
        return self

    def selected(self, host: str) -> HostSelection | None:
        selection = self.hosts.get(host)
        return selection if selection and selection.enabled else None
