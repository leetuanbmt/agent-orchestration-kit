"""Run explicitly selected AOK pytest nodes and refuse skipped/empty outcomes."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def main() -> int:
    root = Path.cwd().resolve()
    tests = root / "tests"
    if not sys.argv[1:]:
        print("Select explicit pytest node IDs in tests/.", file=sys.stderr)
        return 2
    for selector in sys.argv[1:]:
        path = Path(selector.split("::", 1)[0])
        target = (root / path).resolve()
        if (path.is_absolute() or ".." in path.parts or not target.is_relative_to(tests)
                or not target.is_file() or "::" not in selector):
            print("Only explicit project test file/node IDs are accepted.", file=sys.stderr)
            return 2
    with tempfile.TemporaryDirectory(prefix="aok-feature-check-") as tmp:
        xml = Path(tmp) / "result.xml"
        command = [sys.executable, "-m", "pytest", "-q", *sys.argv[1:],
                   "--junitxml", str(xml), "--basetemp", str(Path(tmp) / "base")]
        status = subprocess.run(command, env={**os.environ, "QA_E2E": "1"}, check=False).returncode
        if status:
            return status
        try:
            receipt = ET.parse(xml)
            cases = receipt.findall(".//testcase")
            skipped = [case for case in cases if case.find("skipped") is not None]
        except (OSError, ET.ParseError):
            cases, skipped = [], []
        if not cases or skipped:
            print(f"Feature check not verified: {len(cases)} recorded, {len(skipped)} skipped.", file=sys.stderr)
            return 1
        print(f"Actual pytest receipt: {len(cases)} checks, no skips.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
