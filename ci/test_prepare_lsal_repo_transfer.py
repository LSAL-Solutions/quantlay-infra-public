"""Offline guard tests using frozen pre-migration manifests, never live credentials."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "ci/fixtures/lsal-transfer"
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("lsal_transfer", ROOT / "ci/prepare_lsal_repo_transfer.py")
transfer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transfer)
SYNTHETIC_ID = 987654321


def verified():
    return {"status": "passed", "app_id": transfer.APP_ID, "organization": transfer.ORG,
            "installation_id": SYNTHETIC_ID, "installation_repository_selection": "selected",
            "temporary_token_revoked": True, "token_values_persisted": False,
            "token_permissions": {"contents": "read", "metadata": "read"},
            "access_changes": False, "flux_changed": False,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "repositories": [{"full_name": f"LSAL-Solutions/{name}", "id": index,
                              "default_branch": "main", "head": str(index) * 40}
                             for index, name in enumerate(("quantlay-infra", "quantmodel"), 1)]}


def sources():
    return {path: (FIXTURES / path).read_text() for path in transfer.SOURCE_PATHS}


class VerificationTests(unittest.TestCase):
    def test_accepts_fresh_scoped_verified_identity(self):
        for installation_selection in ("selected", "all"):
            with self.subTest(installation_selection=installation_selection):
                receipt = verified()
                receipt["installation_repository_selection"] = installation_selection
                self.assertEqual(transfer.verified_installation(receipt), SYNTHETIC_ID)

    def test_rejects_wrong_identity_scope_and_unrevoked_tokens(self):
        cases = [("status", "inspection_complete"), ("app_id", 12), ("organization", "other"),
                 ("installation_id", transfer.OLD_INSTALLATION_ID), ("installation_id", "NEW_ID"),
                 ("installation_id", True), ("installation_id", 0),
                 ("installation_repository_selection", "unknown"), ("temporary_token_revoked", False),
                 ("token_values_persisted", True), ("token_permissions", {"contents": "write"}),
                 ("access_changes", True), ("flux_changed", True)]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                receipt = verified()
                receipt[field] = value
                with self.assertRaises(ValueError):
                    transfer.verified_installation(receipt)

    def test_rejects_missing_extra_duplicate_and_unverified_repositories(self):
        for mutation in ("missing", "extra", "duplicate", "revision"):
            with self.subTest(mutation=mutation):
                receipt = verified()
                if mutation == "missing": receipt["repositories"].pop()
                if mutation == "extra": receipt["repositories"].append(dict(receipt["repositories"][0], full_name="LSAL-Solutions/other"))
                if mutation == "duplicate": receipt["repositories"][1] = receipt["repositories"][0]
                if mutation == "revision": receipt["repositories"][0]["head"] = "unknown"
                with self.assertRaises(ValueError):
                    transfer.verified_installation(receipt)

    def test_rejects_stale_future_and_naive_verification(self):
        now = datetime.now(timezone.utc)
        for timestamp in ((now-timedelta(hours=25)).isoformat(), (now+timedelta(hours=1)).isoformat(),
                          now.replace(tzinfo=None).isoformat(), "not-a-time"):
            receipt = verified()
            receipt["recorded_at"] = timestamp
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                transfer.verified_installation(receipt, now=now)


class RenderingTests(unittest.TestCase):
    def test_only_five_scoped_changes_preserve_other_resources(self):
        before = sources()
        after = transfer.render_sources(before, SYNTHETIC_ID)
        self.assertEqual(set(after), set(transfer.SOURCE_PATHS))
        self.assertTrue(all(before[p] != after[p] for p in transfer.SOURCE_PATHS))
        old_arc = transfer.documents(before["platform/arc/secrets.yaml"])
        new_arc = transfer.documents(after["platform/arc/secrets.yaml"])
        self.assertEqual(new_arc[:-1], old_arc)
        self.assertTrue(after["platform/arc/secrets.yaml"].startswith(before["platform/arc/secrets.yaml"]))
        projection = new_arc[-1]["spec"]
        self.assertNotIn("dataFrom", projection)
        self.assertEqual(projection["target"]["template"]["mergePolicy"], "Merge")
        self.assertEqual(projection["target"]["template"]["data"], {"github_app_installation_id": str(SYNTHETIC_ID)})
        self.assertEqual({row["remoteRef"]["property"] for row in projection["data"]}, {"github_app_id", "github_app_private_key"})
        self.assertEqual({row["remoteRef"]["key"] for row in projection["data"]}, {transfer.REMOTE_KEY})
        flux = transfer.named(transfer.documents(after["platform/flux/secrets.yaml"]), "ExternalSecret", "flux-github-app")["spec"]
        self.assertEqual(flux["target"]["template"], transfer.installation_template("githubAppInstallationID", SYNTHETIC_ID))
        self.assertNotIn("github_app_installation_id", {x["remoteRef"]["property"] for x in flux["data"]})
        for repo in ("quantmodel", "quantlay-infra"):
            path = f"platform/arc/runner-{repo}.values.yaml"
            old, new = yaml.safe_load(before[path]), yaml.safe_load(after[path])
            self.assertEqual(new.pop("githubConfigUrl"), f"https://github.com/LSAL-Solutions/{repo}")
            self.assertEqual(new.pop("githubConfigSecret"), "arc-github-app-lsal")
            old.pop("githubConfigUrl"); old.pop("githubConfigSecret")
            self.assertEqual(new, old)

    def test_render_is_idempotent_after_same_verified_patch(self):
        rendered = transfer.render_sources(sources(), SYNTHETIC_ID)
        self.assertEqual(transfer.render_sources(rendered, SYNTHETIC_ID), rendered)

    def test_existing_different_org_installation_is_not_overwritten(self):
        rendered = transfer.render_sources(sources(), SYNTHETIC_ID)
        with self.assertRaisesRegex(ValueError, "differs"):
            transfer.render_sources(rendered, SYNTHETIC_ID + 1)

    def test_source_drift_outside_expected_contract_is_rejected(self):
        text = sources()
        text["platform/flux/secrets.yaml"] = text["platform/flux/secrets.yaml"].replace(
            "property: github_app_private_key", "property: another_private_key")
        with self.assertRaises(ValueError):
            transfer.render_sources(text, SYNTHETIC_ID)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="lsal-transfer-test-")
        self.base = Path(self.temporary.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        for relative in transfer.SOURCE_PATHS:
            target = self.repo / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIXTURES / relative, target)
        self.verification = self.base / "verification.json"
        self.verification.write_text(json.dumps(verified()))

    def tearDown(self):
        self.temporary.cleanup()

    def test_preparation_is_unapplied_and_patch_checks_cleanly(self):
        initial = {p: (self.repo / p).read_bytes() for p in transfer.SOURCE_PATHS}
        output = self.base / "review"
        plan = transfer.prepare(self.repo, self.verification, output)
        self.assertEqual(plan["status"], "prepared_unapplied")
        self.assertFalse(plan["source_files_modified"])
        self.assertFalse(plan["cluster_changes"])
        self.assertFalse(plan["private_key_values_read_or_copied"])
        self.assertEqual({p: (self.repo / p).read_bytes() for p in transfer.SOURCE_PATHS}, initial)
        checked = subprocess.run(["git", "apply", "--check", str(output / "repair.patch")], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_rejects_output_inside_checkout_and_existing_evidence(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            transfer.prepare(self.repo, self.verification, self.repo / "review")
        existing = self.base / "existing"
        existing.mkdir()
        with self.assertRaisesRegex(ValueError, "existing evidence"):
            transfer.prepare(self.repo, self.verification, existing)

    def test_bad_verification_creates_no_patch_or_output_directory(self):
        receipt = verified()
        receipt["status"] = "requires_organization_owner_browser_installation"
        self.verification.write_text(json.dumps(receipt))
        with self.assertRaises(ValueError):
            transfer.prepare(self.repo, self.verification, self.base / "review")
        self.assertFalse((self.base / "review").exists())

    def test_source_symlink_is_rejected(self):
        relative = transfer.SOURCE_PATHS[0]
        source = self.repo / relative
        original = source.read_text()
        source.unlink()
        outside = self.base / "outside.yaml"
        outside.write_text(original)
        source.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlink"):
            transfer.prepare(self.repo, self.verification, self.base / "review")


if __name__ == "__main__":
    unittest.main()
