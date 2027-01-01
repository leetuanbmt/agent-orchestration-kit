"""Run explicitly selected AOK pytest nodes; require an exact, unskipped receipt."""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

import pytest


class NodeReceipt:
    def __init__(self) -> None:
        self.collected: list[str] = []
        self.selected: list[str] = []
        self.deselected: list[str] = []
        self.called: list[str] = []
        self.invalid: list[str] = []

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, items):
        self.collected = [item.nodeid for item in items]
        yield
        self.selected = [item.nodeid for item in items]

    def pytest_deselected(self, items):
        self.deselected.extend(item.nodeid for item in items)

    def pytest_runtest_logreport(self, report):
        if report.when == "call":
            self.called.append(report.nodeid)
        if report.failed or report.skipped or hasattr(report, "wasxfail"):
            self.invalid.append(report.nodeid)


def _matches(nodeid: str, selector: str) -> bool:
    return nodeid == selector or (nodeid.startswith(selector + "[") and nodeid.endswith("]"))


def main() -> int:
    root = Path.cwd().resolve()
    tests = root / "tests"
    selectors = []
    if not sys.argv[1:]:
        print("Select explicit pytest node IDs in tests/.", file=sys.stderr)
        return 2
    for selector in sys.argv[1:]:
        name, sep, node = selector.partition("::")
        path = Path(name)
        target = (root / path).resolve()
        if (path.is_absolute() or ".." in path.parts or not target.is_relative_to(tests)
                or not target.is_file() or not sep or not node):
            print("Only explicit project test file/node IDs are accepted.", file=sys.stderr)
            return 2
        selectors.append(target.relative_to(root).as_posix() + "::" + node)
    if len(set(selectors)) != len(selectors):
        print("Select distinct test node IDs.", file=sys.stderr)
        return 2

    # AOK's own wrapper intentionally ignores ambient test filters and third-party
    # plugin autoload. This is a new Python process from the caller's perspective.
    # Project test hooks remain trusted executable code, not a sandbox boundary.
    os.environ.pop("PYTEST_ADDOPTS", None)
    os.environ.pop("PYTEST_PLUGINS", None)
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ["QA_E2E"] = "1"
    nodes = NodeReceipt()
    with tempfile.TemporaryDirectory(prefix="aok-feature-check-") as tmp:
        xml = Path(tmp) / "result.xml"
        status = pytest.main(["-q", "-o", "addopts=", "-p", "no:cacheprovider", "--rootdir", str(root),
                              *selectors, "--junitxml", str(xml), "--basetemp", str(Path(tmp) / "base")],
                             plugins=[nodes])
        if status:
            return int(status)
        try:
            receipt = ET.parse(xml)
            cases = receipt.findall(".//testcase")
            invalid = [case for case in cases if any(case.find(tag) is not None
                                                     for tag in ("skipped", "failure", "error"))]
        except (OSError, ET.ParseError):
            cases, invalid = [], []
        selected = Counter(nodes.selected)
        exact = (bool(selected) and all(count == 1 for count in selected.values())
                 and selected == Counter(nodes.collected) == Counter(nodes.called)
                 and all(any(_matches(n, s) for n in selected) for s in selectors)
                 and all(any(_matches(n, s) for s in selectors) for n in selected))
        if (not exact or nodes.deselected or nodes.invalid or invalid or len(cases) != len(selected)):
            print(f"Feature check not verified: {len(cases)} recorded, {len(nodes.deselected)} deselected, "
                  f"{len(nodes.invalid)} invalid/skipped; exact requested nodes required.", file=sys.stderr)
            return 1
        print(f"Actual pytest receipt: {len(cases)} checks, exact node IDs, no skips.")
        for nodeid in sorted(selected):
            print(nodeid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
