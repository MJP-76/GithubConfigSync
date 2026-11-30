from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import importlib.util
from pathlib import Path
from unittest.mock import patch

try:
    import yaml
except ImportError:
    yaml = None

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

if importlib.util.find_spec("flask") is None:
    raise unittest.SkipTest("flask is required for server API tests")

import server


class ServerApiSetup:
    def setUp(self) -> None:
        os.environ["FLASK_DEBUG"] = "1"
        self._orig_supervisor_token = os.environ.pop("SUPERVISOR_TOKEN", None)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._data_dir = Path(self._tmp.name) / "data"
        self._config_root = Path(self._tmp.name) / "config"
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._config_root.mkdir(parents=True, exist_ok=True)

        self._orig_data_dir = server.DATA_DIR
        self._orig_supervisor_options = server.SUPERVISOR_OPTIONS_PATH
        self._orig_webui_options = server.WEBUI_OPTIONS_PATH
        self._orig_state = server.STATE_PATH
        self._orig_log = server.LOG_PATH
        self._orig_hash_index = server.HASH_INDEX_PATH
        self._orig_managed_repos = server.MANAGED_REPOS_PATH
        self._orig_device_flow = server.DEVICE_FLOW_PATH
        self._orig_config_root = server.CONFIG_ROOT

        server.DATA_DIR = self._data_dir
        server.SUPERVISOR_OPTIONS_PATH = self._data_dir / "options.json"
        server.WEBUI_OPTIONS_PATH = self._data_dir / "webui_options.json"
        server.STATE_PATH = self._data_dir / "state.json"
        server.LOG_PATH = self._data_dir / "sync.log"
        server.HASH_INDEX_PATH = self._data_dir / "hash_index.json"
        server.MANAGED_REPOS_PATH = self._data_dir / "managed_repos.json"
        server.DEVICE_FLOW_PATH = self._data_dir / "device_flow.json"
        server.CONFIG_ROOT = self._config_root

        self.addCleanup(self._restore_paths)
        self.client = server.app.test_client()

    def _restore_paths(self) -> None:
        server.DATA_DIR = self._orig_data_dir
        server.SUPERVISOR_OPTIONS_PATH = self._orig_supervisor_options
        server.WEBUI_OPTIONS_PATH = self._orig_webui_options
        server.STATE_PATH = self._orig_state
        server.LOG_PATH = self._orig_log
        server.HASH_INDEX_PATH = self._orig_hash_index
        server.MANAGED_REPOS_PATH = self._orig_managed_repos
        server.DEVICE_FLOW_PATH = self._orig_device_flow
        server.CONFIG_ROOT = self._orig_config_root
        if self._orig_supervisor_token is not None:
            os.environ["SUPERVISOR_TOKEN"] = self._orig_supervisor_token

    def _write_options(self, payload: dict[str, object]) -> None:
        server.WEBUI_OPTIONS_PATH.write_text(json.dumps(payload), encoding="utf-8")

class ServerApiTests(ServerApiSetup, unittest.TestCase):
    def test_sync_requires_repository(self) -> None:
        self._write_options(
            {
                "github_repository": "",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
            }
        )

        response = self.client.post("/api/sync")
        body = response.get_json()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(body["ok"])
        self.assertIn("github_repository is required", body["error"])

    def test_sync_dry_run_returns_summary(self) -> None:
        (self._config_root / "automations.yaml").write_text("id: test", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
                "sync_paths": ".",
            }
        )

        response = self.client.post("/api/sync")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertIn("Dry run completed", body["result"])
        self.assertIn("Would upsert", body["result"])
        self.assertEqual(body["summary"]["synced_count"], 1)
        self.assertEqual(body["summary"]["deleted_count"], 0)

    def test_dry_run_does_not_create_the_scan_baseline(self) -> None:
        """A preview must not persist the scan the next real sync diffs against."""
        (self._config_root / "a.yaml").write_text("x: 1\n", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
                "sync_paths": ".",
            }
        )

        self.client.post("/api/sync")

        self.assertFalse(server.HASH_INDEX_PATH.exists())

    def test_dry_run_leaves_an_existing_baseline_untouched(self) -> None:
        """Writing the baseline from a preview is what made the two disagree."""
        (self._config_root / "a.yaml").write_text("x: 1\n", encoding="utf-8")
        (self._config_root / "b.yaml").write_text("y: 2\n", encoding="utf-8")
        baseline = {"a.yaml": "digest-a"}
        server.HASH_INDEX_PATH.write_text(json.dumps(baseline), encoding="utf-8")

        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
                "sync_paths": "a.yaml",
            }
        )
        body = self.client.post("/api/sync").get_json()

        self.assertEqual(body["summary"]["deleted_count"], 0)
        self.assertEqual(
            json.loads(server.HASH_INDEX_PATH.read_text(encoding="utf-8")), baseline
        )

    def test_options_round_trip_include_addon_configs_explicit_true(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
                "include_addon_configs": True,
            }
        )

        response = self.client.get("/api/options")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["include_addon_configs"])

    def test_options_round_trip_auth_method_defaults_to_device_flow(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
            }
        )

        response = self.client.get("/api/options")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["auth_method"], "device_flow")

    def test_safe_config_paths_round_trip_and_reach_sync_config(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
                "safe_config_paths": "blueprints/*.yaml\ncustom/*.yaml",
            }
        )

        body = self.client.get("/api/options").get_json()
        self.assertEqual(body["safe_config_paths"], "blueprints/*.yaml\ncustom/*.yaml")

        config = server._sync_config(server._merge_options())
        self.assertEqual(config.safe_config_paths, ("blueprints/*.yaml", "custom/*.yaml"))

    def test_safe_config_paths_parse_handles_commas_blanks_and_duplicates(self) -> None:
        self.assertEqual(
            server._parse_path_list(" a/*.yaml, ,b/*.yaml\na/*.yaml\n"),
            ("a/*.yaml", "b/*.yaml"),
        )
        self.assertEqual(server._parse_path_list(None), ())
        self.assertEqual(server._parse_path_list(""), ())

    def _valid_options_payload(self, **overrides: object) -> dict:
        payload = {
            "repo_mode": "existing",
            "github_repository": "owner/repo",
            "github_branch": "main",
            "github_token": "t",
            "version_retention_count": 10,
            "dry_run": True,
            "auto_sync_enabled": False,
            "auto_sync_create_release": False,
            "auth_method": "device_flow",
            "sync_mode": "whitelist",
            "include_addon_configs": False,
            "include_media": False,
            "include_share": False,
            "include_ssl": False,
            "include_backups": False,
            "include_www": False,
            "include_pre_releases": False,
        }
        payload.update(overrides)
        return payload

    def test_safe_config_paths_rejects_absolute_and_traversal_patterns(self) -> None:
        for bad in ("/etc/passwd", "..\\secrets", "../outside/*.yaml", "a\\b/*.yaml"):
            valid, message = server._validate_payload(
                self._valid_options_payload(safe_config_paths=bad)
            )
            self.assertFalse(valid, f"{bad} should be rejected")
            self.assertIn("safe_config_paths", message or "")

    def test_safe_config_paths_accepts_valid_relative_globs(self) -> None:
        valid, message = server._validate_payload(
            self._valid_options_payload(
                safe_config_paths="esphome/*.yaml\nblueprints/**/*.yaml"
            )
        )
        self.assertTrue(valid, message)

    def test_sync_paths_round_trip(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
                "sync_paths": "esphome\nblueprints/*.yaml",
            }
        )

        body = self.client.get("/api/options").get_json()
        self.assertEqual(body["sync_paths"], "esphome\nblueprints/*.yaml")
        config = server._sync_config(server._merge_options())
        self.assertEqual(config.sync_paths, ("esphome", "blueprints/*.yaml"))

    def test_validate_rejects_escaping_sync_paths(self) -> None:
        payload = {
            "github_repository": "owner/repo",
            "github_branch": "main",
            "github_token": "t",
            "version_retention_count": 7,
            "dry_run": True,
            "auto_sync_enabled": False,
            "auto_sync_create_release": False,
            "auth_method": "device_flow",
            "sync_mode": "whitelist",
            "sync_paths": "../outside",
        }
        valid, message = server._validate_payload(payload)
        self.assertFalse(valid)
        self.assertIn("sync_paths", message)

    def test_validate_rejects_unknown_sync_mode(self) -> None:
        valid, message = server._validate_payload(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "t",
                "version_retention_count": 7,
                "dry_run": True,
                "auto_sync_enabled": False,
                "auto_sync_create_release": False,
                "auth_method": "device_flow",
                "sync_mode": "everything",
            }
        )
        self.assertFalse(valid)
        self.assertIn("whitelist, blacklist or override", message)

    def test_migration_seeds_config_root_for_existing_install(self) -> None:
        """Whitelist now means nothing selected = nothing synced, so an install
        that already points at a repository must be seeded rather than go quiet."""
        server.SUPERVISOR_OPTIONS_PATH.write_text(
            json.dumps(
                {
                    "github_repository": "owner/repo",
                    "github_branch": "main",
                    "sync_mode": "whitelist",
                    "include_media": True,
                }
            ),
            encoding="utf-8",
        )

        server._migrate_options()

        stored = json.loads(server.WEBUI_OPTIONS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["sync_paths"], ".\nmedia")

    def test_migration_turns_ticked_mounts_into_selections(self) -> None:
        """include_* stopped being a control, so a saved tick has to become an
        explicit selection - otherwise the first save drops the mount and
        /media goes quiet with nothing to explain it."""
        server.SUPERVISOR_OPTIONS_PATH.write_text(
            json.dumps(
                {
                    "github_repository": "owner/repo",
                    "github_branch": "main",
                    "sync_paths": ".",
                    "include_media": True,
                    "include_share": True,
                }
            ),
            encoding="utf-8",
        )

        server._migrate_options()

        stored = json.loads(server.WEBUI_OPTIONS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["sync_paths"], ".\nmedia\nshare")

    def test_migration_leaves_a_fully_reconciled_install_untouched(self) -> None:
        server.SUPERVISOR_OPTIONS_PATH.write_text(
            json.dumps(
                {
                    "github_repository": "owner/repo",
                    "github_branch": "main",
                    "sync_paths": ".\nmedia",
                    "include_media": True,
                }
            ),
            encoding="utf-8",
        )

        server._migrate_options()

        self.assertFalse(server.WEBUI_OPTIONS_PATH.exists())
        stored = json.loads(server.SUPERVISOR_OPTIONS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["sync_paths"], ".\nmedia")  # no duplicate appended

    def test_migration_leaves_a_fresh_install_alone(self) -> None:
        server._migrate_options()
        self.assertFalse(server.WEBUI_OPTIONS_PATH.exists())

    def test_migration_moves_danger_zone_to_override_mode(self) -> None:
        server.SUPERVISOR_OPTIONS_PATH.write_text(
            json.dumps(
                {
                    "github_repository": "owner/repo",
                    "github_branch": "main",
                    "sync_mode": "whitelist",
                    "security_override_all_filters": True,
                }
            ),
            encoding="utf-8",
        )

        server._migrate_options()

        stored = json.loads(server.WEBUI_OPTIONS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["sync_mode"], "override")
        self.assertEqual(stored["sync_paths"], ".")

    def test_tree_top_level_lists_every_root(self) -> None:
        """The picker shows config and all mounts at once, so each can be
        expanded without drilling out and back."""
        body = self.client.get("/api/sync/tree?path=").get_json()

        self.assertTrue(body["ok"])
        self.assertEqual(
            [e["path"] for e in body["entries"]],
            ["config", "addon_configs", "media", "share", "ssl", "backups"],
        )
        self.assertEqual(body["entries"][0]["type"], "root")
        self.assertEqual(body["entries"][0]["select"], ".")
        for mount in body["entries"][1:]:
            self.assertEqual(mount["type"], "mount")
            self.assertEqual(mount["select"], mount["path"])

    def test_tree_lists_config_children_and_omits_runtime_directories(self) -> None:
        (self._config_root / "esphome").mkdir()
        (self._config_root / "esphome" / "kitchen.yaml").write_text("x: 1\n", encoding="utf-8")
        (self._config_root / "node_modules").mkdir()
        (self._config_root / "home-assistant.log").write_text("noise\n", encoding="utf-8")

        body = self.client.get("/api/sync/tree?path=config").get_json()

        entries = {e["name"]: e for e in body["entries"]}
        self.assertIn("esphome", entries)
        self.assertNotIn("node_modules", entries)
        self.assertNotIn("home-assistant.log", entries)
        self.assertEqual(entries["esphome"]["path"], "config/esphome")
        self.assertEqual(entries["esphome"]["select"], "esphome")

        child = self.client.get("/api/sync/tree?path=config/esphome").get_json()
        self.assertEqual(
            [(e["name"], e["select"]) for e in child["entries"]],
            [("kitchen.yaml", "esphome/kitchen.yaml")],
        )
        self.assertEqual(child["parent"], "config")

    def test_tree_mounts_expose_granular_selection_paths(self) -> None:
        """A mount keeps its prefix in sync_paths, so media/photos selects only
        that subtree while still getting /media walked."""
        mount_root = Path(self._tmp.name) / "media"
        (mount_root / "photos" / "2026").mkdir(parents=True)
        (mount_root / "photos" / "2026" / "x.jpg").write_bytes(b"x")

        real = server._sync_tree_roots

        def fake():
            roots = real()
            roots["media"] = mount_root
            return roots

        server._sync_tree_roots = fake
        self.addCleanup(setattr, server, "_sync_tree_roots", real)

        top = self.client.get("/api/sync/tree?path=media").get_json()
        self.assertEqual([(e["name"], e["select"]) for e in top["entries"]], [("photos", "media/photos")])

        nested = self.client.get("/api/sync/tree?path=media/photos/2026").get_json()
        self.assertEqual(
            [(e["name"], e["select"]) for e in nested["entries"]],
            [("x.jpg", "media/photos/2026/x.jpg")],
        )

    def test_tree_marks_suspicious_files(self) -> None:
        (self._config_root / "token_helper.yaml").write_text("x: 1\n", encoding="utf-8")
        body = self.client.get("/api/sync/tree?path=config").get_json()
        flagged = {e["name"]: e["suspicious"] for e in body["entries"]}
        self.assertTrue(flagged.get("token_helper.yaml"))

    def test_tree_rejects_traversal(self) -> None:
        self.assertEqual(self.client.get("/api/sync/tree?path=..").status_code, 400)
        self.assertEqual(self.client.get("/api/sync/tree?path=config/../..").status_code, 400)
        self.assertEqual(self.client.get("/api/sync/tree?path=nonsense").status_code, 400)

    def test_start_device_flow_returns_verification_data(self) -> None:
        self._write_options({"github_client_id": "client-id", "github_branch": "main"})
        with patch("sync.github_client.GitHubClient.start_device_flow") as start_flow:
            start_flow.return_value = {
                "device_code": "device-code",
                "user_code": "ABCD-EFGH",
                "verification_uri": "https://github.com/login/device",
                "interval": 5,
                "expires_in": 900,
            }
            response = self.client.post("/api/auth/device/start", json={})

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["user_code"], "ABCD-EFGH")
        self.assertIn("verification_uri_complete", body)

    def test_complete_device_flow_stores_token(self) -> None:
        server.DEVICE_FLOW_PATH.write_text(
            json.dumps(
                {
                    "client_id": "client-id",
                    "device_code": "device-code",
                    "user_code": "ABCD-EFGH",
                    "verification_uri": "https://github.com/login/device",
                    "interval": 5,
                }
            ),
            encoding="utf-8",
        )
        self._write_options({"github_repository": "owner/repo", "github_branch": "main"})
        with patch("sync.github_client.GitHubClient.exchange_device_code", return_value="gho_testtoken"):
            response = self.client.post("/api/auth/device/complete")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["options"]["github_token"], "********")

    def test_list_repositories_requires_auth_token(self) -> None:
        self._write_options(
            {
                "release_channel": "stable",
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "",
            }
        )
        response = self.client.get("/api/repos")
        body = response.get_json()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(body["ok"])
        self.assertIn("GitHub token is missing", body["error"])

    def test_list_repositories_returns_picker_items(self) -> None:
        self._write_options({"github_repository": "owner/repo", "github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.list_user_repositories") as list_repos:
            list_repos.return_value = [
                {"name": "repo", "full_name": "owner/repo", "private": True},
                {"name": "repo-a", "full_name": "owner/repo-a", "private": True},
                {"name": "repo-b", "full_name": "owner/repo-b", "private": False},
            ]
            with patch("sync.github_client.GitHubClient.list_directory_contents", return_value=[]):
                response = self.client.get("/api/repos")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertGreaterEqual(len(body["repos"]), 2)
        full_names = [r["full_name"] for r in body["repos"]]
        self.assertIn("owner/repo-a", full_names)
        self.assertIn("owner/repo-b", full_names)

    def test_list_managed_repositories_only_returns_marked_repos(self) -> None:
        self._write_options({"github_repository": "owner/repo", "github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.list_user_repositories") as list_repos:
            list_repos.return_value = [
                {"name": "repo-a", "full_name": "owner/repo-a", "private": True, "default_branch": "main"},
                {"name": "repo-b", "full_name": "owner/repo-b", "private": False, "default_branch": "main"},
            ]
            with patch("sync.github_client.GitHubClient.list_directory_contents") as list_contents:
                list_contents.side_effect = [
                    [{"path": server.ADDON_REPO_MARKER_PATH}],  # repo-a: managed
                    [{"path": "README.md"}],                   # repo-b: not managed
                    [{"path": "other.txt"}],                   # current_repo (owner/repo): not managed
                ]
                response = self.client.get("/api/repos/managed")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(len(body["repos"]), 1)
        self.assertEqual(body["repos"][0]["full_name"], "owner/repo-a")
        self.assertTrue(body["repos"][0]["managed"])

    def test_adopt_repository_marks_repo_and_updates_options(self) -> None:
        self._write_options({"github_repository": "", "github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.write_repo_marker") as write_marker:
            response = self.client.post(
                "/api/repos/adopt",
                json={"repository": "owner/repo-a", "private": True},
            )

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["repository"], "owner/repo-a")
        write_marker.assert_called_once()
        saved = json.loads(server.WEBUI_OPTIONS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved["github_repository"], "owner/repo-a")
        self.assertEqual(saved["existing_repo_confirmed_for"], "owner/repo-a")

    def test_create_repository_updates_selected_repository(self) -> None:
        self._write_options({"auth_method": "device_flow", "github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.create_repository") as create_repo:
            create_repo.return_value = {"full_name": "owner/new-config-repo"}
            with patch("sync.github_client.GitHubClient.write_repo_marker") as write_marker:
                with patch("sync.engine.SyncEngine.restore_repo_skeleton") as restore_skeleton:
                    response = self.client.post(
                        "/api/repos/create",
                        json={"name": "new-config-repo", "private": True, "description": "desc"},
                    )

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["repository"], "owner/new-config-repo")
        write_marker.assert_called_once()
        restore_skeleton.assert_called_once()

    def test_create_repository_respects_visibility_choice(self) -> None:
        self._write_options({"auth_method": "device_flow", "github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.create_repository") as create_repo:
            create_repo.return_value = {"full_name": "owner/new-config-repo"}
            with patch("sync.github_client.GitHubClient.write_repo_marker"):
                with patch("sync.engine.SyncEngine.restore_repo_skeleton"):
                    response = self.client.post(
                        "/api/repos/create",
                        json={"name": "new-config-repo", "private": False, "description": "desc"},
                    )

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        create_repo.assert_called_once()
        self.assertFalse(create_repo.call_args.kwargs["private"])

    def test_status_and_diagnostics_do_not_expose_token(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        status = self.client.get("/api/status").get_json()
        diagnostics = self.client.get("/api/diagnostics").get_json()

        self.assertEqual(status["auth"]["token_state"], "configured")
        self.assertEqual(diagnostics["options"]["github_token"], "********")

    def test_changelog_endpoint_returns_latest_five_entries(self) -> None:
        changelog_path = server.CHANGELOG_PATH
        original = changelog_path.read_text(encoding="utf-8") if changelog_path.exists() else None
        self.addCleanup(
            lambda: changelog_path.write_text(original, encoding="utf-8") if original is not None else changelog_path.unlink(missing_ok=True)
        )
        changelog_path.write_text(
            "\n".join(
                [
                    "# Changelog",
                    "",
                    "## Unreleased",
                    "",
                    "- one",
                    "- two",
                    "- three",
                    "- four",
                    "- five",
                    "- six",
                ]
            ),
            encoding="utf-8",
        )

        response = self.client.get("/api/changelog")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["entries"], ["one", "two", "three", "four", "five"])

    def test_create_repository_uses_default_name_when_blank(self) -> None:
        self._write_options({"github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.create_repository") as create_repo:
            create_repo.return_value = {"full_name": "owner/ha-github-config-sync"}
            with patch("sync.github_client.GitHubClient.write_repo_marker"):
                with patch("sync.engine.SyncEngine.restore_repo_skeleton"):
                    response = self.client.post(
                        "/api/repos/create",
                        json={"name": "", "private": True, "description": ""},
                    )

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["repository"], "owner/ha-github-config-sync")
        self.assertEqual(create_repo.call_args.kwargs["name"], "ha-github-config-sync")

    def test_create_repository_defaults_visibility_to_private(self) -> None:
        self._write_options({"auth_method": "device_flow", "github_branch": "main", "github_token": "gho_x"})
        with patch("sync.github_client.GitHubClient.create_repository") as create_repo:
            create_repo.return_value = {"full_name": "owner/ha-github-config-sync"}
            with patch("sync.github_client.GitHubClient.write_repo_marker"):
                with patch("sync.engine.SyncEngine.restore_repo_skeleton"):
                    response = self.client.post(
                        "/api/repos/create",
                        json={"name": "ha-github-config-sync", "description": "desc"},
                    )

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(create_repo.call_args.kwargs["private"])

    def test_create_repository_rejects_non_boolean_private_flag(self) -> None:
        self._write_options({"auth_method": "device_flow", "github_branch": "main", "github_token": "gho_x"})
        response = self.client.post(
            "/api/repos/create",
            json={"name": "ha-github-config-sync", "private": "no", "description": "desc"},
        )

        body = response.get_json()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(body["ok"])
        self.assertIn("private must be true or false", body["error"])

    def test_status_includes_auth_diagnostics(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        response = self.client.get("/api/status")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["auth"]["token_state"], "configured")
        self.assertEqual(body["auth"]["repository_state"], "configured")
        self.assertEqual(body["auth"]["token_saved"], True)
        # /api/status must never block on a live GitHub call; empty cache => "checking"
        self.assertEqual(body["token_health"]["state"], "checking")

    def test_token_health_endpoint_runs_live_check_and_caches(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        with patch("server.GitHubClient._request_json", return_value={"login": "octocat"}):
            response = self.client.get("/api/token/health")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["token_health"]["state"], "valid")

        # The live result must be cached so /api/status picks it up without a new GitHub call
        status_body = self.client.get("/api/status").get_json()
        self.assertEqual(status_body["token_health"]["state"], "valid")

    def test_token_health_reports_missing_without_github_call(self) -> None:
        self._write_options({"github_repository": "owner/repo", "github_branch": "main", "github_token": ""})
        with patch("server.GitHubClient._request_json", side_effect=AssertionError("must not hit GitHub")):
            response = self.client.get("/api/token/health")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "missing")

    def test_status_never_hits_github(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )
        with patch("server.GitHubClient._request_json", side_effect=AssertionError("must not hit GitHub")):
            response = self.client.get("/api/status")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "checking")

    def test_token_health_error_is_short_lived_and_status_degrades_to_checking(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )
        network_error = server.SyncError(
            "GitHub API request failed for GET https://api.github.com/user: timed out"
        )
        with patch("server.GitHubClient._request_json", side_effect=network_error):
            response = self.client.get("/api/token/health")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "error")

        # /api/status must never report a transient failure as "missing"
        status_body = self.client.get("/api/status").get_json()
        self.assertEqual(status_body["token_health"]["state"], "checking")

        # Expire the error cache (30s TTL) and confirm the next live check clears it
        cache_key = server._token_health_cache_key("gho_test")
        state = json.loads(server.STATE_PATH.read_text(encoding="utf-8"))
        state[cache_key]["timestamp"] = time.time() - 60
        server.STATE_PATH.write_text(json.dumps(state), encoding="utf-8")

        with patch("server.GitHubClient._request_json", return_value={"login": "octocat"}):
            response = self.client.get("/api/token/health")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "valid")

    def test_token_health_uses_bounded_timeout_for_github_call(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )
        captured = {}

        def fake_request_json(self, method, url, payload=None, timeout=60):
            captured["timeout"] = timeout
            return {"login": "octocat"}

        with patch("server.GitHubClient._request_json", new=fake_request_json):
            response = self.client.get("/api/token/health")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "valid")
        self.assertEqual(captured["timeout"], 20)

    def test_token_health_non_syncerror_becomes_error_not_500(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )
        with patch("server.GitHubClient._request_json", side_effect=ValueError("boom")):
            response = self.client.get("/api/token/health")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "error")

    def test_sync_options_to_supervisor_uses_self_endpoint_with_wrapped_payload(self) -> None:
        captured = {}

        class FakeResponse:
            status = 200

            def read(self) -> bytes:
                return b'{"result": "ok"}'

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(request, timeout=10):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["data"] = json.loads(request.data.decode())
            captured["authorization"] = request.headers.get("Authorization")
            return FakeResponse()

        os.environ["SUPERVISOR_TOKEN"] = "supervisor-test-token"
        self.addCleanup(lambda: os.environ.pop("SUPERVISOR_TOKEN", None))
        with patch("server.urllib.request.urlopen", side_effect=fake_urlopen):
            server._sync_options_to_supervisor(
                {"github_repository": "owner/repo", "github_token": "secret-token"}
            )

        self.assertEqual(captured["url"], "http://supervisor/addons/self/options")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(
            captured["data"],
            {"options": {"github_repository": "owner/repo", "github_token": "secret-token"}},
        )
        self.assertEqual(captured["authorization"], "Bearer supervisor-test-token")

    def test_sync_options_to_supervisor_filters_to_schema_keys(self) -> None:
        captured = {}

        class FakeResponse:
            status = 200

            def read(self) -> bytes:
                return b'{"result": "ok"}'

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(request, timeout=10):
            captured["data"] = json.loads(request.data.decode())
            return FakeResponse()

        os.environ["SUPERVISOR_TOKEN"] = "supervisor-test-token"
        self.addCleanup(lambda: os.environ.pop("SUPERVISOR_TOKEN", None))
        with patch("server.urllib.request.urlopen", side_effect=fake_urlopen):
            server._sync_options_to_supervisor(
                {
                    "github_repository": "owner/repo",
                    "github_token": "secret-token",
                    "auto_sync_enabled": True,
                    "auto_sync_create_release": False,
                    "sync_interval_minutes": 1440,
                    "superfluous_key": "value",
                }
            )

        self.assertEqual(
            captured["data"],
            {
                "options": {
                    "github_repository": "owner/repo",
                    "github_token": "secret-token",
                    "auto_sync_enabled": True,
                    "auto_sync_create_release": False,
                }
            },
        )

    def test_default_options_no_longer_contain_vestigial_sync_interval(self) -> None:
        self.assertNotIn("sync_interval_minutes", server.DEFAULT_OPTIONS)
        self.assertNotIn("sync_interval_minutes", server.SUPERVISOR_OPTION_KEYS)

    def test_supervisor_option_keys_cover_all_default_options(self) -> None:
        for key in server.DEFAULT_OPTIONS:
            self.assertIn(key, server.SUPERVISOR_OPTION_KEYS)

    RE_SCHEMA_ELEMENT = re.compile(
        r"^(?:"
        r"|bool"
        r"|email"
        r"|url"
        r"|port"
        r"|device(?:\((?P<filter>subsystem=[a-z]+)\))?"
        r"|str(?:\((?P<s_min>\d+)?,(?P<s_max>\d+)?\))?"
        r"|password(?:\((?P<p_min>\d+)?,(?P<p_max>\d+)?\))?"
        r"|int(?:\((?P<i_min>\d+)?,(?P<i_max>\d+)?\))?"
        r"|float(?:\((?P<f_min>[\d\.]+)?,(?P<f_max>[\d\.]+)?\))?"
        r"|match\((?P<match>.*)\)"
        r"|list\((?P<list>.+)\))"
        r"\??$"
    )

    _ADDON_CONFIG_YAML = Path(__file__).resolve().parents[3] / "config.yaml"

    def _addon_schema(self) -> dict:
        if yaml is None:
            self.skipTest("pyyaml is required for config.yaml schema tests")
        with self._ADDON_CONFIG_YAML.open("r", encoding="utf-8") as handle:
            return yaml.safe_load(handle)["schema"]

    def test_addon_config_schema_values_match_supervisor_element_regex(self) -> None:
        self.assertTrue(self._ADDON_CONFIG_YAML.is_file())
        for key, value in self._addon_schema().items():
            if isinstance(value, str):
                self.assertTrue(
                    self.RE_SCHEMA_ELEMENT.match(value),
                    f"invalid schema element for {key}: {value!r}",
                )
            elif isinstance(value, list):
                self.assertGreater(len(value), 0, f"empty nested schema for {key}")
                for item in value:
                    self.assertTrue(
                        self.RE_SCHEMA_ELEMENT.match(str(item)),
                        f"invalid nested schema element for {key}: {item!r}",
                    )
            else:
                self.fail(f"unexpected schema value type for {key}: {type(value)}")

    def test_supervisor_option_keys_match_addon_config_schema(self) -> None:
        self.assertEqual(set(self._addon_schema()), set(server.SUPERVISOR_OPTION_KEYS))

    def test_auto_sync_days_schema_is_nested_optional_int_list(self) -> None:
        self.assertEqual(self._addon_schema()["auto_sync_days"], ["int?"])

    def test_sync_mode_schema_is_pipe_separated_enum(self) -> None:
        self.assertEqual(
            self._addon_schema()["sync_mode"],
            "list(blacklist|whitelist|override)?",
        )

    RE_MAP_STRING = re.compile(
        r"^(data|config|ssl|addons|backup|share|media|homeassistant_config|all_addon_configs|addon_config)(?::(rw|ro))?$"
    )

    _VALID_MAP_TYPES = frozenset(
        {"data", "ssl", "addons", "backup", "share", "media", "homeassistant_config", "all_addon_configs", "addon_config"}
    )

    _DEPRECATED_ARCH = frozenset({"armhf", "armv7", "i386"})

    def _addon_meta(self) -> dict:
        if yaml is None:
            self.skipTest("pyyaml is required for config.yaml map/arch tests")
        with self._ADDON_CONFIG_YAML.open("r", encoding="utf-8") as handle:
            return yaml.safe_load(handle)

    def _addon_map_types(self) -> list[str]:
        meta = self._addon_meta()
        self.assertIsInstance(meta.get("map"), list)
        types = []
        for entry in meta["map"]:
            if isinstance(entry, dict):
                self.assertIn("type", entry)
                entry_type = str(entry["type"])
            else:
                self.assertTrue(
                    self.RE_MAP_STRING.match(str(entry)),
                    f"invalid map entry: {entry!r}",
                )
                entry_type = str(entry).split(":", 1)[0]
            self.assertIn(entry_type, self._VALID_MAP_TYPES, f"unknown map type: {entry_type}")
            types.append(entry_type)
        return types

    def test_addon_config_map_entries_are_valid_supervisor_mounts(self) -> None:
        types = self._addon_map_types()
        self.assertGreater(len(types), 0)
        self.assertNotIn("config", types, "deprecated config map type must not be used")

    def test_addon_config_homeassistant_mount_pins_config_root(self) -> None:
        meta = self._addon_meta()
        entry = next(
            item for item in meta["map"]
            if isinstance(item, dict) and item.get("type") == "homeassistant_config"
        )
        self.assertEqual(entry.get("read_only"), False)
        self.assertEqual(entry.get("path"), "/config")

    def test_addon_config_map_covers_engine_sync_roots(self) -> None:
        types = set(self._addon_map_types())
        for required in ("all_addon_configs", "backup", "share", "media", "ssl"):
            self.assertIn(required, types, f"map missing {required}")

    def test_addon_config_arch_excludes_deprecated_values(self) -> None:
        meta = self._addon_meta()
        self.assertIsInstance(meta.get("arch"), list)
        self.assertTrue(meta["arch"])
        self.assertFalse(set(meta["arch"]) & self._DEPRECATED_ARCH)

    def test_sync_options_to_supervisor_logs_response_body_on_http_error(self) -> None:
        class FakeHttpError(server.urllib.error.HTTPError):
            code = 400

            def __init__(self, body: str) -> None:
                self._body = body.encode()

            def read(self) -> bytes:
                return self._body

        os.environ["SUPERVISOR_TOKEN"] = "supervisor-test-token"
        self.addCleanup(lambda: os.environ.pop("SUPERVISOR_TOKEN", None))

        def raise_http_error(request, timeout=10):
            raise FakeHttpError('{"result":"error","message":"boom"}')

        with patch("server.urllib.request.urlopen", side_effect=raise_http_error):
            with self.assertLogs("server", level="WARNING") as captured:
                server._sync_options_to_supervisor({"github_repository": "owner/repo"})

        self.assertIn("HTTP 400 - {\"result\":\"error\",\"message\":\"boom\"}", "\n".join(captured.output))

    def test_scheduler_single_call_schedules_exactly_one_timer(self) -> None:
        scheduler = server._SyncScheduler()
        created = []
        real_timer = threading.Timer

        def timer_factory(interval, function):
            timer = real_timer(interval, function)
            created.append(timer)
            return timer

        with patch("threading.Timer", side_effect=timer_factory):
            scheduler.restart()
            first = scheduler._timer
            assert first is not None
            scheduler.restart()
            second = scheduler._timer
            assert second is not None

        self.assertEqual(len(created), 2)
        self.assertIs(scheduler._timer, second)
        self.assertIsNot(first, second)
        # cancel() sets the timer's finished event, which is settled the moment
        # restart() returns. Asserting instead that the thread has already
        # exited races with it waking up to notice the cancel - that race is
        # what made this test fail intermittently under a loaded suite, and it
        # is the difference between "the old timer was cancelled" (what is
        # being tested) and "the old timer's thread has finished scheduling"
        # (an implementation detail of threading).
        self.assertTrue(first.finished.is_set())
        self.assertTrue(second.is_alive())

    def test_scheduler_restart_during_inflight_poll_does_not_arm_second_timer(self) -> None:
        scheduler = server._SyncScheduler()
        poll_started = threading.Event()
        release_poll = threading.Event()
        created = []
        real_timer = threading.Timer

        def timer_factory(interval, function):
            timer = real_timer(interval, function)
            created.append(timer)
            return timer

        def blocked_merge_options():
            poll_started.set()
            release_poll.wait(timeout=5)
            return {}

        with patch("threading.Timer", side_effect=timer_factory):
            with patch("server._merge_options", side_effect=blocked_merge_options):
                poll_thread = threading.Thread(target=scheduler._poll)
                poll_thread.start()
                self.assertTrue(poll_started.wait(timeout=5))
                scheduler.restart()
                restart_timer = scheduler._timer
                release_poll.set()
                poll_thread.join(timeout=5)
                self.assertFalse(poll_thread.is_alive())

        self.assertEqual(len(created), 1)
        self.assertIs(scheduler._timer, restart_timer)

    def test_set_options_ignores_masked_token_placeholder(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "real-token",
                "dry_run": True,
            }
        )
        response = self.client.post(
            "/api/options",
            json={
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "********",
                "dry_run": True,
            },
        )
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["options"]["github_token"], "********")
        self.assertEqual(server._merge_options()["github_token"], "real-token")

    def test_diagnostics_bundle_masks_token(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        response = self.client.get("/api/diagnostics")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["options"]["github_token"], "********")
        self.assertEqual(body["auth"]["token_state"], "configured")
        self.assertIn("token_health", body)

    def test_status_reports_missing_token_health(self) -> None:
        self._write_options({"github_repository": "owner/repo", "github_branch": "main", "github_token": ""})
        response = self.client.get("/api/status")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["token_health"]["state"], "missing")

    def test_ignore_recommendations_round_trip_to_local_gitignore(self) -> None:
        response = self.client.get("/api/ignore/recommendations")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertGreater(len(body["patterns"]), 0)

        selected = [item["pattern"] for item in body["patterns"][:2]]
        response = self.client.post("/api/ignore/recommendations", json={"patterns": selected})
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        gitignore = (self._config_root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(selected[0], gitignore)

    def test_cancel_sync_endpoint_sets_state_flag(self) -> None:
        response = self.client.post("/api/sync/cancel")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        status = self.client.get("/api/status").get_json()
        self.assertTrue(status["cancel_sync"])

    def test_clean_sync_returns_summary_and_updates_state(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
                "existing_repo_confirmed_for": "owner/repo",
            }
        )
        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine.clean_remote_tree.return_value = None
            engine._github.probe_repository.return_value = (True, "Repository probe succeeded")
            engine.sensitive_files.return_value = []
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=[],
                    total_files=1,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=1, skipped_count=0, total_files=1, message="Sync completed."
            )
            response = self.client.post("/api/sync/clean")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["result"], "Sync completed.")
        self.assertIsNotNone(body["state"].get("last_scan"))

    def test_clean_sync_forces_live_upload_even_when_dry_run_is_enabled(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
                "existing_repo_confirmed_for": "owner/repo",
            }
        )

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine.clean_remote_tree.return_value = None
            engine._github.probe_repository.return_value = (True, "Repository probe succeeded")
            engine.sensitive_files.return_value = []
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=[],
                    total_files=1,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=1, skipped_count=0, total_files=1, message="Sync completed."
            )
            response = self.client.post("/api/sync/clean")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["result"], "Sync completed.")

    def test_clean_sync_uses_clean_plan_without_wiping(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
                "existing_repo_confirmed_for": "owner/repo",
            }
        )

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine._github.probe_repository.return_value = (True, "Repository probe succeeded")
            engine.sensitive_files.return_value = []
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=[],
                    total_files=1,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=1, skipped_count=0, total_files=1, message="Sync completed."
            )
            response = self.client.post("/api/sync/clean")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["result"], "Sync completed.")
        engine.clean_remote_tree.assert_not_called()

    def test_clean_repo_endpoint_deletes_only_files_missing_locally(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine._github.write_repo_marker.return_value = {"ok": True}
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=["stale.yaml", "old/cache.json"],
                    total_files=3,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "aaa", "stale.yaml": "bbb", "old/cache.json": "ccc"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=0, deleted_count=2, skipped_count=0, total_files=3, message="Clean repo completed."
            )
            response = self.client.post("/api/sync/clean-repo")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertIn("Deleted 2 file(s)", body["result"])
        engine.clean_remote_tree.assert_not_called()
        engine.restore_repo_skeleton.assert_not_called()
        self.assertEqual(engine.clean_plan.call_count, 1)
        call_plan = engine.run.call_args[0][0]
        self.assertEqual(call_plan.added, [])
        self.assertEqual(call_plan.changed, [])
        self.assertEqual(call_plan.removed, ["stale.yaml", "old/cache.json"])
        # This run is dry_run:True, and it used to assert the marker WAS
        # written - the endpoint's bug, pinned by its own test. A preview that
        # has reached GitHub has previewed nothing.
        engine._github.write_repo_marker.assert_not_called()

    def test_nuke_repo_requires_typed_confirmation(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            response = self.client.post(
                "/api/sync/nuke-repo",
                json={"confirm": "RESET owner/repo"},
            )

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        engine.nuke_remote_tree.assert_called_once_with(reset_history=True)
        engine.delete_all_releases_and_tags.assert_called_once()
        engine.restore_repo_skeleton.assert_called_once()
        engine._github.write_repo_marker.assert_called_once()

    def test_nuke_repo_rejects_missing_confirmation(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            response = self.client.post("/api/sync/nuke-repo", json={"confirm": "RESET wrong"})

        body = response.get_json()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(body["ok"])
        engine.nuke_remote_tree.assert_not_called()
        engine.delete_all_releases_and_tags.assert_not_called()

    def test_clean_upload_allows_empty_existing_repository(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
                "existing_repo_confirmed_for": "owner/repo",
            }
        )
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine._github.list_directory_contents.return_value = []
            engine._github.probe_repository.return_value = (True, "Repository probe succeeded")
            engine._github.write_repo_marker.return_value = {"ok": True}
            engine.sensitive_files.return_value = []
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=[],
                    total_files=1,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=0, skipped_count=0, total_files=1, message="Sync completed."
            )
            response = self.client.post("/api/sync/clean")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        engine.clean_remote_tree.assert_not_called()
        engine._github.write_repo_marker.assert_called_once()

    def test_manual_sync_endpoint_uses_retention_days(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )
        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine._github.probe_repository.return_value = (True, "Repository probe succeeded")
            engine.plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=[],
                    total_files=1,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=0, skipped_count=0, total_files=1, message="Sync completed."
            )
            response = self.client.post("/api/sync/manual")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertIn("Would upsert", body["result"])

    def test_manual_sync_respects_dry_run_mode(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
            }
        )
        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine.plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"],
                    changed=[],
                    removed=[],
                    total_files=1,
                    oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            response = self.client.post("/api/sync/manual")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertIn("Would upsert", body["result"])
        engine.plan.assert_called_once()

    def test_device_flow_persists_token_to_both_option_files(self) -> None:
        server.DEVICE_FLOW_PATH.write_text(
            json.dumps(
                {
                    "client_id": "client-id",
                    "device_code": "device-code",
                    "user_code": "ABCD-EFGH",
                    "verification_uri": "https://github.com/login/device",
                    "interval": 5,
                }
            ),
            encoding="utf-8",
        )
        self._write_options({"github_repository": "owner/repo", "github_branch": "main"})
        with patch("server.GitHubClient.exchange_device_code", return_value="gho_persisted"):
            response = self.client.post("/api/auth/device/complete")

        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertIn("gho_persisted", server.SUPERVISOR_OPTIONS_PATH.read_text(encoding="utf-8"))
        self.assertIn("gho_persisted", server.WEBUI_OPTIONS_PATH.read_text(encoding="utf-8"))

    def test_all_include_flags_default_to_false_when_keys_missing(self) -> None:
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "token",
                "dry_run": True,
            }
        )

        sync_config = server._sync_config(server._merge_options())

        for flag in (
            "include_www",
            "include_media",
            "include_share",
            "include_ssl",
            "include_backups",
            "include_addon_configs",
        ):
            self.assertFalse(
                getattr(sync_config, flag),
                f"{flag} must default to false unless explicitly selected",
            )

    def test_include_pre_releases_defaults_to_false_and_round_trips(self) -> None:
        self.assertFalse(server.DEFAULT_OPTIONS["include_pre_releases"])
        self.assertIn("include_pre_releases", server.SUPERVISOR_OPTION_KEYS)

        response = self.client.get("/api/options")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(body["include_pre_releases"])

        response = self.client.post(
            "/api/options", json={"include_pre_releases": True, "github_branch": "main"}
        )
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(body["options"]["include_pre_releases"])

        response = self.client.get("/api/options")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["include_pre_releases"])

    def test_parse_release_version(self) -> None:
        self.assertEqual(server._parse_release_version("v1.6.2"), (1, 6, 2))
        self.assertEqual(server._parse_release_version("1.6.2"), (1, 6, 2))
        self.assertEqual(server._parse_release_version("1.7.0-beta.1"), (1, 7, 0))
        self.assertEqual(server._parse_release_version("10.0"), (10, 0))
        self.assertIsNone(server._parse_release_version(""))
        self.assertIsNone(server._parse_release_version("sync-21-09-26-03-00-00"))
        self.assertIsNone(server._parse_release_version(None))

    def _fake_release(self, tag: str, prerelease: bool = False) -> dict[str, object]:
        return {
            "tag_name": tag,
            "prerelease": prerelease,
            "draft": False,
            "created_at": "2026-09-21T00:00:00Z",
        }

    @staticmethod
    def _next_minor(span: int = 1) -> str:
        major, minor, *_ = server.APP_VERSION.split(".")
        return f"v{major}.{int(minor) + span}.0"

    def test_update_check_ignores_prereleases_when_disabled(self) -> None:
        next_stable = self._next_minor()
        releases = [
            self._fake_release(next_stable, prerelease=False),
            self._fake_release(f"{self._next_minor(2)}-beta.1", prerelease=True),
        ]
        with patch("server.GitHubClient.list_releases", return_value=releases):
            result = server._addon_update_check(server._merge_options())

        self.assertTrue(result["ok"])
        self.assertFalse(result["include_pre_releases"])
        self.assertTrue(result["update_available"])
        self.assertEqual(result["latest_stable"]["tag"], next_stable)
        self.assertEqual(result["latest_candidate"]["tag"], next_stable)
        self.assertFalse(result["latest_candidate"]["prerelease"])
        self.assertEqual(result["available_count"], 1)
        self.assertEqual([a["tag"] for a in result["available"]], [next_stable])
        self.assertFalse(result["available"][0]["prerelease"])

    def test_update_check_counts_prereleases_when_enabled(self) -> None:
        self._write_options({"include_pre_releases": True})
        next_stable = self._next_minor()
        next_prerelease = f"{self._next_minor(2)}-beta.1"
        releases = [
            self._fake_release(next_stable, prerelease=False),
            self._fake_release(next_prerelease, prerelease=True),
        ]
        with patch("server.GitHubClient.list_releases", return_value=releases):
            result = server._addon_update_check(server._merge_options())

        self.assertTrue(result["ok"])
        self.assertTrue(result["include_pre_releases"])
        self.assertTrue(result["update_available"])
        self.assertEqual(result["latest_stable"]["tag"], next_stable)
        self.assertEqual(result["latest_candidate"]["tag"], next_prerelease)
        self.assertTrue(result["latest_candidate"]["prerelease"])
        self.assertEqual(result["available_count"], 2)
        self.assertEqual(
            [a["tag"] for a in result["available"]],
            [next_prerelease, next_stable],
        )
        self.assertTrue(result["available"][0]["prerelease"])
        self.assertFalse(result["available"][1]["prerelease"])

    def test_update_check_available_excludes_installed_and_older(self) -> None:
        current = f"v{server.APP_VERSION}"
        older = self._next_minor(-1)
        next_stable = self._next_minor()
        next_prerelease = f"{self._next_minor(2)}-beta.1"
        releases = [
            self._fake_release(current, prerelease=False),
            self._fake_release(older, prerelease=False),
            self._fake_release(next_prerelease, prerelease=True),
            self._fake_release(next_stable, prerelease=False),
        ]
        self._write_options({"include_pre_releases": True})
        with patch("server.GitHubClient.list_releases", return_value=releases):
            result = server._addon_update_check(server._merge_options())

        self.assertEqual(
            [a["tag"] for a in result["available"]],
            [next_prerelease, next_stable],
        )
        self.assertEqual(result["available_count"], 2)
        self.assertTrue(result["available"][0]["prerelease"])

        self._write_options({"include_pre_releases": False})
        with patch("server.GitHubClient.list_releases", return_value=releases):
            result = server._addon_update_check(server._merge_options())

        self.assertEqual([a["tag"] for a in result["available"]], [next_stable])
        self.assertEqual(result["available_count"], 1)
        self.assertFalse(result["available"][0]["prerelease"])

    def test_update_check_only_newer_prerelease_needs_enable(self) -> None:
        at_installed_stable = f"v{server.APP_VERSION}"
        next_prerelease = f"{self._next_minor(2)}-beta.1"
        releases = [
            self._fake_release(at_installed_stable, prerelease=False),
            self._fake_release(next_prerelease, prerelease=True),
        ]
        with patch("server.GitHubClient.list_releases", return_value=releases):
            disabled = server._addon_update_check(server._merge_options())
        self.assertFalse(disabled["update_available"])
        self.assertEqual(disabled["latest_candidate"]["tag"], at_installed_stable)
        self.assertEqual(disabled["available_count"], 0)
        self.assertEqual(disabled["available"], [])

        self._write_options({"include_pre_releases": True})
        with patch("server.GitHubClient.list_releases", return_value=releases):
            enabled = server._addon_update_check(server._merge_options())
        self.assertTrue(enabled["update_available"])
        self.assertEqual(enabled["latest_candidate"]["tag"], next_prerelease)

    def test_update_check_caches_and_skips_github_second_call(self) -> None:
        next_stable = self._next_minor()
        with patch(
            "server.GitHubClient.list_releases",
            return_value=[self._fake_release(next_stable, prerelease=False)],
        ) as mock_list:
            first = self.client.get("/api/update-check").get_json()
            second = self.client.get("/api/update-check").get_json()

        self.assertEqual(first["update_check"]["latest_candidate"]["tag"], next_stable)
        self.assertEqual(second["update_check"]["latest_candidate"]["tag"], next_stable)
        self.assertEqual(mock_list.call_count, 1)

    def test_update_check_fails_soft_on_network_error(self) -> None:
        with patch(
            "server.GitHubClient.list_releases",
            side_effect=server.SyncError("GitHub API request failed: timeout"),
        ):
            response = self.client.get("/api/update-check")
        body = response.get_json()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(body["update_check"]["ok"])
        self.assertIn("timeout", body["update_check"]["error"])


class AuthBehaviorTests(unittest.TestCase):
    """Tests for the new _require_auth() behavior."""

    def setUp(self) -> None:
        # Clear FLASK_DEBUG to test real auth behavior
        os.environ.pop("FLASK_DEBUG", None)
        self._orig_supervisor_token = os.environ.pop("SUPERVISOR_TOKEN", None)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._data_dir = Path(self._tmp.name) / "data"
        self._config_root = Path(self._tmp.name) / "config"
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._config_root.mkdir(parents=True, exist_ok=True)

        self._orig_data_dir = server.DATA_DIR
        self._orig_supervisor_options = server.SUPERVISOR_OPTIONS_PATH
        self._orig_webui_options = server.WEBUI_OPTIONS_PATH
        self._orig_state = server.STATE_PATH
        self._orig_log = server.LOG_PATH
        self._orig_hash_index = server.HASH_INDEX_PATH
        self._orig_managed_repos = server.MANAGED_REPOS_PATH
        self._orig_device_flow = server.DEVICE_FLOW_PATH
        self._orig_config_root = server.CONFIG_ROOT

        server.DATA_DIR = self._data_dir
        server.SUPERVISOR_OPTIONS_PATH = self._data_dir / "options.json"
        server.WEBUI_OPTIONS_PATH = self._data_dir / "webui_options.json"
        server.STATE_PATH = self._data_dir / "state.json"
        server.LOG_PATH = self._data_dir / "sync.log"
        server.HASH_INDEX_PATH = self._data_dir / "hash_index.json"
        server.MANAGED_REPOS_PATH = self._data_dir / "managed_repos.json"
        server.DEVICE_FLOW_PATH = self._data_dir / "device_flow.json"
        server.CONFIG_ROOT = self._config_root

        self.addCleanup(self._restore_paths)
        self.client = server.app.test_client()

    def _restore_paths(self) -> None:
        server.DATA_DIR = self._orig_data_dir
        server.SUPERVISOR_OPTIONS_PATH = self._orig_supervisor_options
        server.WEBUI_OPTIONS_PATH = self._orig_webui_options
        server.STATE_PATH = self._orig_state
        server.LOG_PATH = self._orig_log
        server.HASH_INDEX_PATH = self._orig_hash_index
        server.MANAGED_REPOS_PATH = self._orig_managed_repos
        server.DEVICE_FLOW_PATH = self._orig_device_flow
        server.CONFIG_ROOT = self._orig_config_root
        if self._orig_supervisor_token is not None:
            os.environ["SUPERVISOR_TOKEN"] = self._orig_supervisor_token

    def _write_options(self, payload: dict[str, object]) -> None:
        server.WEBUI_OPTIONS_PATH.write_text(json.dumps(payload), encoding="utf-8")

    def test_get_without_auth_returns_401(self) -> None:
        self._write_options({"github_token": "secret-token"})
        for endpoint in (
            "/api/options",
            "/api/repos",
            "/api/repos/managed",
            "/api/repos/cached",
            "/api/diagnostics",
            "/api/changelog",
            "/api/ignore/recommendations",
        ):
            response = self.client.get(endpoint)
            self.assertEqual(response.status_code, 401, f"{endpoint} should require auth")

    def test_post_without_auth_returns_401(self) -> None:
        self._write_options({"github_token": "secret-token"})
        for endpoint in (
            "/api/sync/manual",
            "/api/options",
            "/api/ignore/recommendations",
            "/api/ignore/recommendations/reset",
            "/api/repos/adopt",
            "/api/repos/create",
            "/api/sync",
            "/api/sync/cancel",
            "/api/sync/clean",
            "/api/sync/clean-repo",
            "/api/sync/nuke-repo",
            "/api/auth/device/start",
            "/api/auth/device/complete",
        ):
            response = self.client.post(endpoint, json={})
            self.assertEqual(response.status_code, 401, f"{endpoint} should require auth")

    def test_get_with_valid_bearer_token_succeeds(self) -> None:
        self._write_options({"github_token": "my-secret-token"})
        response = self.client.get(
            "/api/options",
            headers={"Authorization": "Bearer my-secret-token"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertIn("github_token", body)

    def test_get_with_invalid_bearer_token_fails(self) -> None:
        self._write_options({"github_token": "my-secret-token"})
        response = self.client.get(
            "/api/options",
            headers={"Authorization": "Bearer wrong-token"},
        )
        self.assertEqual(response.status_code, 401)

    def test_get_with_malformed_auth_header_fails(self) -> None:
        self._write_options({"github_token": "my-secret-token"})
        response = self.client.get(
            "/api/options",
            headers={"Authorization": "NotBearer token"},
        )
        self.assertEqual(response.status_code, 401)

    def test_health_and_root_remain_open(self) -> None:
        # /api/health should not require auth
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

class AppLoggingTests(unittest.TestCase):
    """The sync lifecycle has to be able to reach the add-on log.

    server.py silences werkzeug but never configures logging, so Python's
    fallback handler dropped everything below WARNING. The sync engine's start
    and finish lines are INFO, so a sync that ran perfectly was indistinguishable
    in the log from one that never started - the precise ambiguity that made a
    stalled sync undiagnosable.
    """

    def test_the_entrypoint_enables_info_level_logging(self) -> None:
        source = (Path(__file__).resolve().parents[1] / "server.py").read_text(
            encoding="utf-8"
        )
        entrypoint = source.split('if __name__ == "__main__":', 1)[1]
        self.assertIn("logging.basicConfig(", entrypoint)
        self.assertIn("level=logging.INFO", entrypoint)

    def test_werkzeug_stays_silenced(self) -> None:
        """Turning on INFO must not turn on per-request logging."""
        import logging

        source = (Path(__file__).resolve().parents[1] / "server.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('logging.getLogger("werkzeug").setLevel(logging.ERROR)', source)
        self.assertEqual(logging.getLogger("werkzeug").level, logging.ERROR)

class ManualSyncSelectionTests(ServerApiSetup, unittest.TestCase):
    """The Sync button must sync what the user selected.

    /api/sync/manual re-created its SyncConfig from the field list a v0.2.11
    copy had. SyncConfig has grown five fields since, and every one of them was
    dropped: sync_paths, safe_config_paths, security_override_all_filters and
    repo_layout. The manual sync therefore always ran whitelist with an empty
    selection, scanned nothing and reported "Sync completed" - while the
    scheduled sync, which never rebuilt, kept working and made the fault look
    intermittent rather than total.
    """

    def _options(self) -> dict[str, object]:
        return {
            "github_repository": "owner/repo",
            "github_branch": "main",
            "github_token": "gho_test",
            "dry_run": False,
            "repo_mode": "existing",
            "existing_repo_confirmed_for": "owner/repo",
            "sync_mode": "whitelist",
            "sync_paths": ".\naddon_configs",
            "safe_config_paths": "blueprints",
            "security_override_all_filters": True,
            "repo_layout": "flat",
        }

    def _captured_config(self, endpoint: str) -> tuple[object, object]:
        """POST an endpoint with SyncEngine stubbed, returning (config, response)."""
        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine.plan.return_value = (
                unittest.mock.MagicMock(
                    added=[], changed=[], removed=[], total_files=1, oversized=[],
                    unmatched=[],
                ),
                {"a": "b"},
            )
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"], changed=[], removed=[], total_files=1, oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine.clean_remote_tree.return_value = None
            engine.sensitive_files.return_value = []
            engine._github.probe_repository.return_value = (True, "ok")
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=0, skipped_count=0,
                total_files=1, message="Sync completed.",
            )
            response = self.client.post(endpoint)
        self.assertEqual(response.status_code, 200, response.get_json())
        return engine_cls.call_args.args[0], response.get_json()

    def test_the_manual_sync_keeps_every_selection_field(self) -> None:
        self._write_options(self._options())

        config, body = self._captured_config("/api/sync/manual")

        self.assertTrue(body["ok"])
        self.assertEqual(config.sync_paths, (".", "addon_configs"))
        self.assertEqual(config.safe_config_paths, ("blueprints",))
        self.assertTrue(config.security_override_all_filters)
        self.assertEqual(config.repo_layout, "flat")
        self.assertEqual(config.sync_mode, "whitelist")
        self.assertFalse(config.dry_run)

    def test_clean_upload_keeps_the_selection_and_forces_live(self) -> None:
        """Clean must write - but must not abandon the layout to do it.

        The rebuild forced dry_run off while dropping repo_layout, so on a flat
        repository Clean Upload would have staged files under config/ beside the
        ones already sitting at the root.
        """
        self._write_options(self._options())

        config, body = self._captured_config("/api/sync/clean")

        self.assertTrue(body["ok"])
        self.assertFalse(config.dry_run)
        self.assertEqual(config.sync_paths, (".", "addon_configs"))
        self.assertEqual(config.repo_layout, "flat")

    def test_the_manual_sync_actually_uploads_the_selected_file(self) -> None:
        """End to end, with only the GitHub transport stubbed.

        This is the assertion that would have caught the bug: a file the user
        selected has to reach the plan.
        """
        (self._config_root / "automations.yaml").write_text("id: test", encoding="utf-8")
        self._write_options(self._options())

        client = unittest.mock.MagicMock()
        client.get_branch_head_sha.return_value = "headsha"
        client.get_commit_tree_sha.return_value = "basetree"
        client.create_blob.return_value = "blob1"
        client.create_git_tree.return_value = {"sha": "treesha"}
        client.create_git_commit.return_value = {"sha": "commitsha"}
        client.update_branch_ref.return_value = {"object": {"sha": "commitsha"}}
        client.probe_repository.return_value = (True, "ok")

        with patch("sync.engine.GitHubClient", return_value=client):
            response = self.client.post("/api/sync/manual")

        body = response.get_json()
        self.assertEqual(response.status_code, 200, body)
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["summary"]["total_files"], 1)
        self.assertEqual(body["summary"]["synced_count"], 1)
        self.assertEqual(body["summary"]["deleted_count"], 0)


class ConfigConstructionTests(unittest.TestCase):
    """No config construction outside the builders may drop a selection field.

    Every one of these bugs starts the same way: someone re-creates SyncConfig
    by copying the fields they remember, and the ones added later disappear
    silently. A stale copy is indistinguishable from a working sync, because an
    empty selection reports success.
    """

    FIELDS = (
        "sync_paths",
        "safe_config_paths",
        "security_override_all_filters",
        "repo_layout",
        "sync_mode",
    )

    @staticmethod
    def _constructions(source: str):
        import re as _re

        for match in _re.finditer(r"SyncConfig\(", source):
            depth = 0
            for index in range(match.end() - 1, len(source)):
                if source[index] == "(":
                    depth += 1
                elif source[index] == ")":
                    depth -= 1
                    if depth == 0:
                        break
            yield source[: match.start()].count("\n") + 1, source[match.start(): index + 1]

    def test_every_construction_carries_the_selection_fields(self) -> None:
        source = (APP_ROOT / "server.py").read_text(encoding="utf-8")
        for line, body in self._constructions(source):
            dropped = [f for f in self.FIELDS if f not in body]
            self.assertFalse(dropped, f"server.py:{line} drops {', '.join(dropped)}")

    def test_manual_and_clean_do_not_rebuild_the_config(self) -> None:
        source = (APP_ROOT / "server.py").read_text(encoding="utf-8")
        manual = source.split("def trigger_manual_sync", 1)[1]
        manual = manual.split("def ", 1)[0]
        clean = source.split("def trigger_clean_sync", 1)[1]
        clean = clean.split("\n@app.", 1)[0]
        for name, body in (("manual", manual), ("clean", clean)):
            self.assertNotIn(
                "SyncConfig(", body, f"{name} sync re-creates SyncConfig from a stale field list"
            )

class LayoutOptionTests(ServerApiSetup, unittest.TestCase):
    """The Layout dropdown and the migration tick box have to reach disk.

    _persist_options replaces the options file wholesale, so any key missing
    from the candidate is erased on every save. repo_layout was missing
    entirely: the dropdown changed the value in the browser and lost it on the
    way to disk, silently reverting to the prefixed default - which is why a
    repository could be restructured without anybody choosing it.
    """

    def _base_options(self) -> dict[str, object]:
        return {
            "github_repository": "owner/repo",
            "github_branch": "main",
            "github_token": "gho_test",
            "dry_run": True,
            "repo_layout": "flat",
            "sync_mode": "whitelist",
            "sync_paths": ".",
        }

    def test_a_layout_the_user_already_set_survives_a_save(self) -> None:
        """A payload without the key must not reset what is stored."""
        self._write_options(self._base_options())

        response = self.client.post("/api/options", json={"github_repository": "owner/repo"})

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(server._merge_options().get("repo_layout"), "flat")

    def test_the_layout_can_be_changed_and_is_stored(self) -> None:
        self._write_options(self._base_options())

        self.client.post("/api/options", json={"repo_layout": "prefixed"})

        self.assertEqual(server._merge_options().get("repo_layout"), "prefixed")

    def test_an_unknown_layout_never_takes_hold(self) -> None:
        self._write_options(self._base_options())

        self.client.post("/api/options", json={"repo_layout": "../../etc"})

        self.assertEqual(server._merge_options().get("repo_layout"), "prefixed")

    def test_the_migration_flag_round_trips(self) -> None:
        self._write_options(self._base_options())

        self.client.post("/api/options", json={"migrate_layout": True})
        self.assertTrue(server._merge_options().get("migrate_layout"))

        self.client.post("/api/options", json={"migrate_layout": False})
        self.assertFalse(server._merge_options().get("migrate_layout"))

    def test_status_exposes_the_migration_marker(self) -> None:
        """The tick box greys out from state, which status polls two seconds apart."""
        self._write_options(self._base_options())

        body = self.client.get("/api/status").get_json()
        self.assertFalse(body.get("layout_migrated"))

        server.STATE_PATH.write_text(json.dumps({"layout_migrated": True}), encoding="utf-8")
        body = self.client.get("/api/status").get_json()
        self.assertTrue(body.get("layout_migrated"))

    def _post_manual(self, options: dict[str, object]) -> tuple[object, object, object]:
        """Run /api/sync/manual with the engine stubbed; return (config, response, state)."""
        self._write_options(options)
        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine.plan.return_value = (
                unittest.mock.MagicMock(
                    added=["one.txt"], changed=[], removed=["old.txt"],
                    total_files=1, oversized=[],
                    unmatched=[],
                ),
                {"one.txt": "abc"},
            )
            engine._github.probe_repository.return_value = (True, "ok")
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=1, deleted_count=1, skipped_count=0,
                total_files=1, message="Sync completed.",
            )
            response = self.client.post("/api/sync/manual")
        return engine_cls.call_args.args[0], response, server._load_state()

    def test_a_live_migration_is_recorded_once_it_has_run(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        options = {
            **self._base_options(),
            "dry_run": False,
            "repo_layout": "prefixed",
            "migrate_layout": True,
            "existing_repo_confirmed_for": "owner/repo",
        }

        config, response, state = self._post_manual(options)

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(config.migrate_layout, "the engine must be told the migration is armed")
        self.assertTrue(state.get("layout_migrated"), "the tick box would never grey out")

    def test_a_dry_run_greys_nothing_out(self) -> None:
        (self._config_root / "one.txt").write_text("one", encoding="utf-8")
        options = {**self._base_options(), "migrate_layout": True, "dry_run": True}

        config, response, state = self._post_manual(options)

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertNotIn("layout_migrated", state, "a preview must not spend the tick box")

class LayoutControlTests(unittest.TestCase):
    """The UI must always be able to reach a prefixed layout.

    The Layout dropdown and the migration tick box both answered "where do
    files land?", so the dropdown went. That leaves one control carrying the
    whole requirement, and one of them - the dropdown - had already been dead
    for months without anything noticing. These read the markup itself: a
    control that no longer exists but is still wired up is precisely the kind
    of defect that passes every functional test, because nothing exercises it.
    """

    def _html(self) -> str:
        return (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")

    def test_the_dropdown_is_replaced_by_exactly_one_tick_box(self) -> None:
        html = self._html()
        self.assertNotIn('id="repoLayout"', html, "the dropdown should be gone")
        self.assertEqual(html.count('id="migrateLayoutChk"'), 1)
        self.assertEqual(html.count('id="migrateLayoutHelp"'), 1)

    def test_nothing_still_reaches_for_the_removed_dropdown(self) -> None:
        html = self._html()
        for dead in ("repoLayout", "LAYOUT_HELP", "applyRepoLayout"):
            self.assertNotIn(dead, html, f"{dead} is referenced but no longer defined")

    def test_ticking_is_the_only_way_the_layout_becomes_prefixed(self) -> None:
        """An un-ticked save must not change a stored flat layout."""
        html = self._html()
        self.assertIn('repo_layout: migrating ? "prefixed" : undefined', html)
        self.assertIn("const migrating = Boolean(el.migrateLayoutChk", html)

    def test_the_tick_box_lives_with_the_selection_controls(self) -> None:
        """It used to be in the Danger Zone, where nothing explains the layout."""
        html = self._html()
        danger = html.split('summary class="section-title" style="cursor: pointer; color: var(--err)"', 1)[1]
        self.assertNotIn('id="migrateLayoutChk"', danger, "tick box should have moved out")
        layout_block = html.split("<span>Layout:</span>", 1)[1]
        self.assertIn('id="migrateLayoutChk"', layout_block.split("</div>", 1)[0])

class ModeNoteTests(unittest.TestCase):
    """A mode change never un-syncs anything, and the UI has to say so once.

    Everything else in the app is silent on it: a file that leaves scope stays
    in the repository, and no clean-up reaches GitHub history. The note is a
    statement of fact rather than advice - the consequences are the user's to
    weigh, but the fact is not something they can discover by using the
    product, because nothing visibly happens.
    """

    def test_the_note_sits_under_the_mode_control(self) -> None:
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        mode_block = html.split("<span>Mode:</span>", 1)[1]
        inside = mode_block.split("</div>", 1)[0]
        self.assertIn("it does not", inside)
        self.assertIn("its history", inside)
        # Both controls live in a collapsed section, so naming one without
        # saying where it is leaves the reader with a control they cannot find.
        self.assertIn("Clean Repo", inside)
        self.assertIn("Reset Repo", inside)
        self.assertIn("Danger Zone", inside)

    def test_the_danger_zone_holds_no_mode_navigation(self) -> None:
        """A note saying "Override lives with the mode now, not here" was there.

        It answered a question only users who remembered Override moving would
        ask, and pointed at a control the same section already told you to use.
        The Danger Zone exists to hold things that delete; cross-section
        navigation does not belong in it.
        """
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        danger = html.split('color: var(--err)"><strong>Danger Zone</strong>', 1)[1]
        danger = danger.split("</details>", 1)[0]
        self.assertNotIn("Override", danger)
        self.assertNotIn("Sync Selection", danger)

    def test_the_note_does_not_read_like_a_warning_label(self) -> None:
        """Kept to a statement of fact; it is help text, not a policy page."""
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        note = html.split("<span>Mode:</span>", 1)[1].split("</div>", 1)[0]
        note = note.split("Switching mode", 1)[1]
        self.assertLess(len(note), 400, "the note should stay short")

class ModeDefaultTests(unittest.TestCase):
    """The default mode must agree with itself everywhere it is stated.

    It appears in the Supervisor schema (first value wins), the option
    defaults, the SyncConfig dataclass, two JavaScript fallbacks and the order
    of the dropdown. Miss one and the server applies a mode the UI is not
    showing - which is how the Layout dropdown stayed decorative for months
    without anything noticing.
    """

    def _read(self, *parts: str) -> str:
        return (APP_ROOT.joinpath(*parts)).read_text(encoding="utf-8")

    def test_the_supervisor_schema_states_blacklist_first(self) -> None:
        # The first value in a Supervisor list() schema is the default applied
        # when the option is absent.
        schema = (APP_ROOT.parents[1] / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("sync_mode: list(blacklist|whitelist|override)?", schema)

    def test_no_code_path_still_defaults_to_whitelist(self) -> None:
        server = self._read("server.py")
        self.assertNotIn('get("sync_mode", "whitelist")', server)
        self.assertNotIn('or "whitelist"', server)
        self.assertIn('"sync_mode": "blacklist"', server)

    def test_the_engine_default_is_blacklist(self) -> None:
        import dataclasses

        field = next(
            f for f in dataclasses.fields(server.SyncConfig) if f.name == "sync_mode"
        )
        self.assertEqual(field.default, "blacklist")

    def test_the_dropdown_lists_blacklist_first(self) -> None:
        html = self._read("static", "index.html")
        options = re.findall(r'<option value="(whitelist|blacklist|override)"', html)
        self.assertEqual(options, ["blacklist", "whitelist", "override"])

    def test_the_javascript_fallbacks_match(self) -> None:
        html = self._read("static", "index.html")
        self.assertNotIn('|| "whitelist"', html)
        self.assertNotIn(': "whitelist"', html.split("const MODE_HELP", 1)[-1])
        self.assertIn('|| "blacklist"', html)

class BlacklistPanelTests(unittest.TestCase):
    """Blacklist hides the picker, so it must not talk about selecting.

    The panel that says "Anything else you have selected" is the only thing
    on screen in that mode - the tree and the selected-paths list are both
    hidden by applySyncMode() - so the sentence described a state the reader
    could neither see nor change. The carry-over behaviour it referred to is
    real and stays; it is documented in docs/syncing.md, where someone can
    act on it.
    """

    def _panel(self) -> str:
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        return html.split('id="blacklistPanel"', 1)[1].split("</div>", 1)[0]

    def test_the_panel_does_not_ask_about_selections(self) -> None:
        panel = self._panel()
        self.assertNotIn("you have selected", panel)
        self.assertNotIn("/media", panel)

    def test_it_still_names_the_default_folders(self) -> None:
        panel = self._panel()
        self.assertIn("/config", panel)
        self.assertIn("/addon_configs", panel)

class BaselineWriteGuardTests(ServerApiSetup, unittest.TestCase):
    """A preview must never move the scan baseline.

    The baseline is what the next real sync diffs against, so a dry run that
    rewrites it makes the following run agree with its own preview instead of
    with the repository - everything that was about to change is suddenly
    "already done". _ensure_repo_marker is guarded alongside it for the same
    reason: a preview that has reached GitHub has previewed nothing.

    Two endpoints were unguarded: the scheduler and Clean Repo. Clean Upload
    and Reset are listed because they force dry_run off or reset deliberately,
    and the manual sync returns before it reaches its write.
    """

    # Function -> why an unguarded write here is correct.
    FORCED_LIVE = {
        "trigger_manual_sync": "returns on dry_run before reaching the write",
        "trigger_clean_sync": "replace(sync_config, dry_run=False) - Clean Upload is always live",
        "trigger_nuke_repo": "a reset deliberately empties the baseline",
    }

    @staticmethod
    def _enclosing_function(lines: list[str], index: int) -> str:
        for line in reversed(lines[:index]):
            stripped = line.lstrip()
            if line.startswith(("def ", "    def ")) and stripped.startswith("def "):
                return stripped[4:stripped.index("(")]
        return "?"

    def test_every_baseline_write_is_guarded_or_known_live(self) -> None:
        source = (APP_ROOT / "server.py").read_text(encoding="utf-8")
        lines = source.splitlines()
        unguarded: list[str] = []
        for i, line in enumerate(lines):
            if "_save_json(HASH_INDEX_PATH" not in line:
                continue
            indent = len(line) - len(line.lstrip())
            guarded = any(
                previous.strip().startswith("if not sync_config.dry_run")
                and (len(previous) - len(previous.lstrip())) < indent
                for previous in lines[max(0, i - 6):i]
            )
            if guarded:
                continue
            fn = self._enclosing_function(lines, i)
            if fn not in self.FORCED_LIVE:
                unguarded.append(f"{fn} line {i + 1}")
        self.assertEqual(
            unguarded, [],
            "a dry run would rewrite the baseline here: " + ", ".join(unguarded),
        )

    def test_clean_repo_preview_writes_nothing(self) -> None:
        """The endpoint that was actually reachable as a preview."""
        baseline = server.HASH_INDEX_PATH
        baseline.write_text(json.dumps({"sentinel": "abc"}), encoding="utf-8")
        self._write_options(
            {"github_repository": "owner/repo", "github_branch": "main",
             "github_token": "gho_test", "dry_run": True}
        )

        with patch("server.SyncEngine") as engine_cls:
            engine = engine_cls.return_value
            engine._github.write_repo_marker.return_value = {"ok": True}
            engine.clean_plan.return_value = (
                unittest.mock.MagicMock(added=[], changed=[], removed=["stale.yaml"],
                                        total_files=1, oversized=[],
                                        unmatched=[]),
                {"stale.yaml": "bbb"},
            )
            engine.run.return_value = unittest.mock.MagicMock(
                synced_count=0, deleted_count=1, skipped_count=0,
                total_files=1, message="Clean repo completed. Deleted 1 file(s).",
            )
            response = self.client.post("/api/sync/clean-repo")

        self.assertEqual(response.status_code, 200, response.get_json())
        engine._github.write_repo_marker.assert_not_called()
        self.assertEqual(
            json.loads(baseline.read_text(encoding="utf-8")),
            {"sentinel": "abc"},
            "a preview rewrote the baseline the next real sync diffs against",
        )

class DryRunDisclosureTests(unittest.TestCase):
    """A preview must not show a subset as though it were the whole plan.

    _plan_summary caps each file list at 50 while the counts stay complete, so
    a plan can send 50 names beside a count of 70. A user reported exactly that
    - "I'm absolutely sure i didn't see my config/template.yaml in the dry run
    list", while the count said 70 - and a preview that under-reports what it
    is asking you to approve defeats the only reason to run one.
    """

    def test_the_summary_truncates_but_the_counts_do_not(self) -> None:
        from sync.models import SyncPlan

        summary = server._plan_summary(
            SyncPlan(added=[f"config/f{i}.yaml" for i in range(70)],
                     changed=[], removed=[], total_files=70, oversized=[])
        )
        self.assertEqual(summary["added_count"], 70)
        self.assertEqual(len(summary["added_files"]), 50)
        self.assertLess(len(summary["added_files"]), summary["added_count"],
                        "the test premise: names and counts do not agree")

    def test_the_panel_tells_the_user_how_many_were_withheld(self) -> None:
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        panel = html.split("function renderDryRunPlan", 1)[1].split("\n      }", 1)[0]
        self.assertIn("more not shown", panel, "truncation must be disclosed")
        # The disclosure has to be driven by the full counts, not by the list.
        self.assertIn("upsertTotal", panel)
        self.assertIn("deleteTotal", panel)
        self.assertIn("oversizedTotal", panel)

class UnmatchedSelectionDisclosureTests(unittest.TestCase):
    """The panel that names a dead selection has to exist and be filled.

    A control that exists but is wired to nothing passes every functional
    test, because nothing exercises it - so the markup is asserted on as
    well as the data that feeds it.
    """

    def test_the_summary_carries_the_entries_and_the_full_count(self) -> None:
        from sync.models import SyncPlan

        summary = server._plan_summary(
            SyncPlan(added=[], changed=[], removed=[], total_files=0,
                     unmatched=[f"config/p{i} — no files matched" for i in range(70)])
        )
        self.assertEqual(summary["unmatched_count"], 70)
        self.assertEqual(len(summary["unmatched"]), 50,
                         "same cap as the file lists, so the panel cannot read as complete")

    def test_the_grid_holds_a_field_for_them(self) -> None:
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('id="dryRunUnmatched"'), 1,
                         "exactly one field, so there is one place to look")
        grid = html.split('class="dry-run-grid"', 1)[1].split("</details>", 1)[0]
        self.assertIn("Selections that matched nothing", grid)
        self.assertIn('id="dryRunUnmatched"', grid)

    def test_the_render_function_fills_the_field(self) -> None:
        html = (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        panel = html.split("function renderDryRunPlan", 1)[1].split("\n      }", 1)[0]
        self.assertIn("dryRunUnmatched", panel)
        # Driven by the count rather than the capped list, like the others.
        self.assertIn("unmatched_count", panel)
        self.assertIn("unmatchedTotal", panel)

class UnmatchedSelectionEndpointTests(ServerApiSetup, unittest.TestCase):
    """The whole chain, with the engine left unstubbed.

    The pieces are covered elsewhere, but only a run through the real engine
    proves that an option written to disk reaches the JSON the browser reads
    - which is the path the reporter of the original problem was on when
    nothing was said at all.
    """

    def test_a_dead_selection_reaches_the_dry_run_response(self) -> None:
        (self._config_root / ".storage").mkdir()
        (self._config_root / ".storage" / "lovelace").write_text("{}", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
                "sync_mode": "whitelist",
                "safe_config_paths": "config/.storage",
            }
        )

        response = self.client.post("/api/sync/manual")

        body = response.get_json()
        self.assertEqual(response.status_code, 200, body)
        self.assertEqual(body["summary"]["unmatched_count"], 1)
        self.assertIn("config/.storage", body["summary"]["unmatched"][0])
        self.assertIn("excluded in every mode", body["summary"]["unmatched"][0])
        self.assertIn("1 selection matched nothing", body["result"])

    def test_a_live_sync_carries_it_in_the_saved_result(self) -> None:
        """The panel empties on reload; last_result is what is still there."""
        (self._config_root / ".storage").mkdir()
        (self._config_root / ".storage" / "lovelace").write_text("{}", encoding="utf-8")
        self._write_options(
            {
                "github_repository": "owner/repo",
                "github_branch": "main",
                "github_token": "gho_test",
                "dry_run": True,
                "sync_mode": "whitelist",
                "safe_config_paths": "config/.storage",
            }
        )

        self.client.post("/api/sync/manual")

        state = server._load_state()
        self.assertIn("1 selection matched nothing", state.get("last_result") or "")
        self.assertEqual(state["last_scan"]["unmatched_count"], 1)


class ThemeOptionTests(ServerApiSetup, unittest.TestCase):
    """The theme has to reach disk and survive a save that omits it.

    _persist_options replaces the options file wholesale, so a key missing from
    the candidate is erased on every save. The theme is also read back by the
    UI on load, which means a value that resets silently would repaint the page
    on the next poll-free reload without anyone choosing it.
    """

    def _base_options(self) -> dict[str, object]:
        return {
            "github_repository": "owner/repo",
            "github_branch": "main",
            "github_token": "gho_test",
            "dry_run": True,
            "theme": "dark",
        }

    def test_the_default_is_auto(self) -> None:
        body = self.client.get("/api/options").get_json()

        self.assertEqual(body.get("theme"), "auto")

    def test_a_theme_can_be_chosen_and_is_stored(self) -> None:
        self._write_options(self._base_options())

        self.client.post("/api/options", json={"theme": "light"})

        self.assertEqual(server._merge_options().get("theme"), "light")

    def test_a_save_without_the_key_keeps_the_stored_theme(self) -> None:
        self._write_options(self._base_options())

        response = self.client.post("/api/options", json={"github_repository": "owner/repo"})

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(server._merge_options().get("theme"), "dark")

    def test_an_unknown_theme_never_takes_hold(self) -> None:
        self._write_options(self._base_options())

        self.client.post("/api/options", json={"theme": "midnight-neon"})

        self.assertEqual(server._merge_options().get("theme"), "dark")

    def test_the_theme_reaches_the_configuration_tab(self) -> None:
        """Supervisor only accepts keys the schema lists, so the push needs it."""
        self.assertIn("theme", server.SUPERVISOR_OPTION_KEYS)


class ThemeControlTests(unittest.TestCase):
    """The picker has to exist, be wired, and agree with the schema.

    Controls here have gone decorative before: a missed key in the save
    payload, or a missing listener, passes every functional test because
    nothing exercises the markup. These read the file itself.
    """

    def _html(self) -> str:
        return (APP_ROOT / "static" / "index.html").read_text(encoding="utf-8")

    def _schema(self) -> str:
        return (APP_ROOT.parents[1] / "config.yaml").read_text(encoding="utf-8")

    def test_the_schema_states_auto_first(self) -> None:
        # The first value of a Supervisor list() schema is the default.
        self.assertIn("theme: list(auto|light|dark)?", self._schema())

    def test_there_is_exactly_one_picker_with_three_choices(self) -> None:
        html = self._html()
        self.assertEqual(html.count('id="themeMode"'), 1)
        choices = re.findall(r'<option value="(auto|light|dark)">', html)
        self.assertEqual(choices, ["auto", "light", "dark"])

    def test_the_picker_sits_in_the_header(self) -> None:
        html = self._html()
        before_badge = html.split('id="versionBadge"', 1)[0]
        self.assertIn('id="themeMode"', before_badge, "the theme picker should be in the header")

    def test_the_picker_is_wired_to_repaint_and_save(self) -> None:
        html = self._html()
        self.assertIn('el.themeMode.addEventListener("change"', html)
        self.assertIn("applyTheme(el.themeMode.value)", html)
        self.assertIn('theme: el.themeMode.value || "auto"', html)
        self.assertIn("el.themeMode.value = THEME_MODES.includes(data.theme)", html)

    def test_the_theme_is_applied_before_the_stylesheet(self) -> None:
        """Otherwise a dark page flashes its light palette on every load."""
        html = self._html()
        self.assertIn('setAttribute("data-theme"', html)
        self.assertLess(html.index('setAttribute("data-theme"'), html.index("<style>"))

    def test_the_dark_palette_exists(self) -> None:
        html = self._html()
        self.assertIn(':root[data-theme="dark"]', html)
        self.assertIn("color-scheme: dark;", html)

    def test_following_the_device_is_honoured(self) -> None:
        html = self._html()
        self.assertIn("(prefers-color-scheme: dark)", html)
        self.assertIn('if ((el.themeMode.value || "auto") === "auto") applyTheme("auto")', html)


if __name__ == "__main__":
    unittest.main()
