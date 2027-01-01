"""Fast package-integrity negative controls, independent of native runners."""
import os
from pathlib import Path
import tempfile
import unittest

from build import MAC_CLI_EXECUTABLE, MAC_DESKTOP_EXECUTABLE, package_receipt
from smoke import verify_payload


class ReceiptTests(unittest.TestCase):
    def test_mac_launcher_names_are_distinct_on_case_insensitive_apfs(self):
        self.assertNotEqual(MAC_CLI_EXECUTABLE.casefold(), MAC_DESKTOP_EXECUTABLE.casefold())

    def test_missing_root_is_not_an_empty_payload(self):
        with tempfile.TemporaryDirectory() as name:
            with self.assertRaisesRegex(RuntimeError, "payload root"):
                package_receipt(Path(name) / "not-installed")

    def test_unexpected_metadata_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "distribution-receipt.json").write_text("unexpected payload file")
            self.assertIn("distribution-receipt.json", package_receipt(root))

    def test_actual_hash_path_type_and_mode_drift_are_rejected(self):
        old = {
            "missing": {"sha256": "old", "executable": False},
            "changed": {"sha256": "trusted", "executable": False},
            "type": {"link": "safe"},
            "mode": {"sha256": "same", "executable": True},
            "Case": {"sha256": "same", "executable": False},
        }
        new = {
            "extra": {"sha256": "new", "executable": False},
            "changed": {"sha256": "different", "executable": False},
            "type": {"sha256": "not-a-link", "executable": False},
            "mode": {"sha256": "same", "executable": False},
            "case": {"sha256": "same", "executable": False},
        }
        report = {}
        with self.assertRaisesRegex(RuntimeError, "installed payload differs"):
            verify_payload(new, old, report)
        diff = report["payload_comparison"]
        self.assertEqual(diff["missing_examples"], ["Case", "missing"])
        self.assertEqual(diff["extra_examples"], ["case", "extra"])
        self.assertEqual([item["path"] for item in diff["changed_examples"]], ["changed", "mode", "type"])
        self.assertEqual(diff["changed_examples"][0]["actual"]["sha256"], "different")

    def test_exact_payload_passes_without_omitting_fields(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            file = root / "launcher"
            file.write_bytes(b"original")
            if os.name != "nt":
                file.chmod(0o755)
            receipt = package_receipt(root)
            report = {}
            verify_payload(package_receipt(root), receipt, report)
            self.assertEqual(report["payload_comparison"]["changed_count"], 0)
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "installed payload differs"):
                verify_payload(package_receipt(root), receipt, report)


if __name__ == "__main__":
    unittest.main()
