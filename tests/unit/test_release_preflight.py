"""Fixture driver regression tests; these do not claim installed UI coverage."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import subprocess
import sys
import traceback
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_script(path):
    spec = spec_from_file_location(path.stem, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# @pt.id QC-UNIT-PW-CACHE
# @pt.item Browser cache survives isolated TLS HOME
# @pt.condition default or explicitly selected Playwright browser cache
# @pt.expected Cache path preserved; synthetic HOME remains isolated
# @pt.target scripts/companion_dogfood.py
# @pt.method unit
# @pt.legacy none
@pytest.mark.parametrize("explicit", [None, "0", "/explicit/browser-cache"])
def test_browser_cache_survives_disposable_home(monkeypatch, tmp_path, explicit):
    script = load_script(ROOT / "scripts/companion_dogfood.py")
    cache = tmp_path / "original-cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    if explicit is None:
        monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    else:
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", explicit)
    isolated = tmp_path / "disposable"
    env = script.browser_environment(isolated)
    assert env["HOME"] == str(isolated)
    assert env["XDG_CONFIG_HOME"] == str(isolated / ".config")
    assert env["PLAYWRIGHT_BROWSERS_PATH"] == (explicit or str(cache / "ms-playwright"))


# @pt.id QC-UNIT-ANDROID-SAFE-DIAG
# @pt.item Credential-free failure diagnostics
# @pt.condition mask includes password field and known app error
# @pt.expected Only allowlisted state and safe resource metadata
# @pt.target mobile/scripts/android-e2e.py
# @pt.method unit
# @pt.legacy none
def test_android_failure_diagnostic_excludes_sensitive_text(monkeypatch, tmp_path):
    monkeypatch.setenv("ANDROID_SERIAL", "emulator-fixture")
    monkeypatch.setenv("AOK_MOBILE_EVIDENCE", str(tmp_path))
    mobile = ROOT / "mobile/scripts"
    monkeypatch.syspath_prepend(str(mobile))
    script = load_script(mobile / "android-e2e.py")
    node = ET.fromstring(
        '<node package="dev.aok.companion" class="android.widget.EditText" '
        'resource-id="dev.aok.companion:id/pairing_code" bounds="[1,2][3,4]" '
        'text="secret-example" content-desc="private-description" password="true"/>'
    )
    monkeypatch.setattr(script, "adb", lambda *a, **kw: b"topResumedActivity=ActivityRecord{123 u0 dev.aok.companion/.MainActivity t1}")
    error = ET.fromstring(
        '<node package="dev.aok.companion" text="Pairing code rejected, used or expired. '
        'Check it, or restart Companion on the host."/>'
    )
    unrelated = ET.fromstring('<node package="other.app" text="Enter the code printed on the host."/>')
    script.record_ui_failure("pairing code field", 3, [node, error, unrelated], "ParseError")
    raw = (tmp_path / "android-ui-failure.json").read_text()
    report = json.loads(raw)
    assert "secret-example" not in raw and "private-description" not in raw
    assert report["last_hierarchy_error"] == "ParseError"
    assert report["known_app_errors"] == ["PAIRING_REJECTED"]
    assert "Pairing code rejected" not in raw
    assert report["resumed_activity"] == ["dev.aok.companion/.MainActivity"]
    assert report["visible_nodes"][0]["resource-id"] == "dev.aok.companion:id/pairing_code"


# @pt.id QC-UNIT-ANDROID-FRESH-HIERARCHY
# @pt.item Fresh native hierarchy
# @pt.condition UI automation dump fails after clearing previous hierarchy
# @pt.expected No stale XML; safe stage and exception class
# @pt.target mobile/scripts/android-e2e.py
# @pt.method unit
# @pt.legacy none
def test_android_hierarchy_uses_fresh_dump_and_safe_error(monkeypatch, tmp_path):
    monkeypatch.setenv("ANDROID_SERIAL", "emulator-fixture")
    monkeypatch.setenv("AOK_MOBILE_EVIDENCE", str(tmp_path))
    mobile = ROOT / "mobile/scripts"
    monkeypatch.syspath_prepend(str(mobile))
    script = load_script(mobile / "android-e2e.py")
    calls = []

    def adb(*args, **kwargs):
        calls.append(args)
        if args[:3] == ("shell", "uiautomator", "dump"):
            raise RuntimeError("raw-output-could-contain-secrets")
        return b""

    monkeypatch.setattr(script, "adb", adb)
    with pytest.raises(script.HierarchyError, match="^dump: RuntimeError$"):
        script.nodes()
    assert calls == [
        ("shell", "rm", "-f", "/sdcard/aok-ui.xml"),
        ("shell", "uiautomator", "dump", "/sdcard/aok-ui.xml"),
    ]


# @pt.id QC-UNIT-ANDROID-NO-BACK
# @pt.item Native form submission
# @pt.condition Masked password entered and actual control selected
# @pt.expected No raw Back navigation; direct button and safe receipt
# @pt.target mobile/scripts/android-e2e.py
# @pt.method unit
# @pt.legacy none
def test_native_pair_submit_never_dispatches_global_back(monkeypatch, tmp_path):
    monkeypatch.setenv("ANDROID_SERIAL", "emulator-fixture")
    monkeypatch.setenv("AOK_MOBILE_EVIDENCE", str(tmp_path))
    mobile = ROOT / "mobile/scripts"
    monkeypatch.syspath_prepend(str(mobile))
    script = load_script(mobile / "android-e2e.py")
    actions = []
    monkeypatch.setattr(script, "tap", lambda item: actions.append(("tap", item)))
    monkeypatch.setattr(script, "input_text", lambda value, secret=False:
                        actions.append(("input", value, secret)))
    def button(value, *, scroll=False):
        actions.append(("find", value, scroll))
        return "native-button"
    monkeypatch.setattr(script, "button_node", button)
    monkeypatch.setattr(script, "find", lambda *a, **kw: {"text": "•" * len("fixture-token")})
    monkeypatch.setattr(script, "adb", lambda *a, **kw: pytest.fail("unexpected raw ADB navigation"))
    script.submit_field("native-code", "fixture-token", "Pair", secret=True)
    assert actions == [
        ("tap", "native-code"), ("input", "fixture-token", True),
        ("find", "Pair", True), ("tap", "native-button")]
    receipt = (tmp_path / "android-pairing-submissions.json").read_text()
    assert "fixture-token" not in receipt
    assert json.loads(receipt) == [{"expected_length": 13, "tap_completed": True,
                                    "seconds_since_issued": None, "seconds_since_issued_at_submit": None, "kind": "masked",
                                    "observed_length": 13, "matches": None}]


# @pt.id QC-UNIT-ANDROID-LENGTH
# @pt.item Reject known pairing field mismatch
# @pt.condition Actual observed masked field length differs from input
# @pt.expected Do not submit; record length only without token
# @pt.target mobile/scripts/android-e2e.py
# @pt.method unit
# @pt.legacy none
def test_native_pair_input_mismatch_stops_before_button_tap(monkeypatch, tmp_path):
    monkeypatch.setenv("ANDROID_SERIAL", "emulator-fixture")
    monkeypatch.setenv("AOK_MOBILE_EVIDENCE", str(tmp_path))
    mobile = ROOT / "mobile/scripts"
    monkeypatch.syspath_prepend(str(mobile))
    script = load_script(mobile / "android-e2e.py")
    monkeypatch.setattr(script, "tap", lambda item: None)
    monkeypatch.setattr(script, "input_text", lambda *a, **kw: None)
    monkeypatch.setattr(script, "find", lambda *a, **kw: {"text": "••"})
    monkeypatch.setattr(script, "button_node", lambda *a, **kw: pytest.fail("must not submit incomplete token"))
    monkeypatch.setattr(script, "adb", lambda *a, **kw: b"")
    with pytest.raises(AssertionError, match="expected input metadata"):
        script.submit_field("code-field", "fixture-token", "Pair", secret=True)
    raw = (tmp_path / "android-ui-failure.json").read_text()
    assert "fixture-token" not in raw and "••" not in raw
    obs, = json.loads(raw)["pairing_submissions"]
    assert obs["observed_length"] == 2 and obs["expected_length"] == 13
    assert obs["tap_completed"] is False and obs["matches"] is None
    assert script.observe_password("abc", "abc")["matches"] is True
    assert script.observe_password("abc", "xyz")["matches"] is False
    assert script.observe_password("abc", "One-time code")["observed_length"] is None


# @pt.id QC-UNIT-ANDROID-SECRET-INPUT-TIMEOUT
# @pt.item Secret emulator command failure cannot disclose pairing input
# @pt.condition Real child times out while receiving a synthetic code argument
# @pt.expected Safe failure message; normal non-secret timeout preserved
# @pt.target mobile/scripts/companion_fixture.py
# @pt.method unit
# @pt.legacy none
def test_native_secret_input_timeout_hides_command_and_traceback():
    script = load_script(ROOT / "mobile/scripts/companion_fixture.py")
    canary = "synthetic-secret-canary"
    args = [sys.executable, "-c", "import time; time.sleep(2)", canary]
    with pytest.raises(RuntimeError, match="^emulator test input failed$") as caught:
        script.run(args, timeout=0.05, secret=True)
    assert canary not in "".join(traceback.format_exception(caught.value))
    with pytest.raises(subprocess.TimeoutExpired):
        script.run(args, timeout=0.05, secret=False)
