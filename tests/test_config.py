"""Tests for jbix/config.py — config loading and helpers."""

import os
import time
from unittest.mock import MagicMock, patch

import pytest
import yaml

import jbix.config as config
from jbix.constants import (
    DEFAULT_PRIORITY_MAP,
    DEFAULT_RESOLUTION_MAP,
    DEFAULT_SEVERITY_MAP,
    DEFAULT_STATUS_MAP,
)

SAMPLE_CONFIG = [
    {
        "whiteboard_tag": "fxp",
        "parameters": {
            "jira_project_key": "FXP",
            "steps": {
                "existing": [
                    "update_issue_summary",
                    "maybe_update_issue_priority",
                    "sync_whiteboard_labels",
                ]
            },
        },
    },
    {
        "whiteboard_tag": "fxpe",
        "parameters": {
            "jira_project_key": "FXPE",
            "steps": {"existing": []},
        },
    },
]

SAMPLE_YAML = yaml.dump(SAMPLE_CONFIG)


# ---------------------------------------------------------------------------
# _is_cache_fresh / get_config cache logic
# ---------------------------------------------------------------------------


class TestCacheFreshness:
    def test_missing_file_is_not_fresh(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config, "CACHE_PATH", tmp_path / "missing.yaml")
        assert config._is_cache_fresh() is False

    def test_fresh_file_is_fresh(self, tmp_path, monkeypatch):
        p = tmp_path / "jbi_config.yaml"
        p.write_text(SAMPLE_YAML)
        monkeypatch.setattr(config, "CACHE_PATH", p)
        assert config._is_cache_fresh() is True

    def test_stale_file_is_not_fresh(self, tmp_path, monkeypatch):
        p = tmp_path / "jbi_config.yaml"
        p.write_text(SAMPLE_YAML)
        old_mtime = time.time() - 25 * 3600
        os.utime(p, (old_mtime, old_mtime))
        monkeypatch.setattr(config, "CACHE_PATH", p)
        assert config._is_cache_fresh() is False


class TestGetConfig:
    def test_loads_from_fresh_cache(self, tmp_path, monkeypatch):
        p = tmp_path / "jbi_config.yaml"
        p.write_text(SAMPLE_YAML)
        monkeypatch.setattr(config, "CACHE_PATH", p)

        with patch.object(config, "_fetch_raw") as mock_fetch:
            result = config.get_config()
        mock_fetch.assert_not_called()
        assert len(result) == 2
        assert result[0]["whiteboard_tag"] == "fxp"

    def test_fetches_and_caches_when_stale(self, tmp_path, monkeypatch):
        p = tmp_path / "jbi_config.yaml"
        p.write_text(SAMPLE_YAML)
        old_mtime = time.time() - 25 * 3600
        os.utime(p, (old_mtime, old_mtime))
        monkeypatch.setattr(config, "CACHE_PATH", p)

        new_config = [{"whiteboard_tag": "new-tag", "parameters": {}}]
        with patch.object(config, "_fetch_commit", return_value=None), \
                patch.object(config, "_fetch_raw", return_value=yaml.dump(new_config)):
            result = config.get_config()
        assert result[0]["whiteboard_tag"] == "new-tag"
        assert p.read_text()  # cache was written

    def test_fetches_when_no_cache(self, tmp_path, monkeypatch):
        p = tmp_path / "missing.yaml"
        monkeypatch.setattr(config, "CACHE_PATH", p)

        with patch.object(config, "_fetch_commit", return_value=None), \
                patch.object(config, "_fetch_raw", return_value=SAMPLE_YAML):
            result = config.get_config()
        assert result[0]["whiteboard_tag"] == "fxp"
        assert p.exists()  # cache was created

    def test_raises_on_non_list_yaml(self, tmp_path, monkeypatch):
        p = tmp_path / "bad.yaml"
        p.write_text("key: value\n")  # dict, not list
        monkeypatch.setattr(config, "CACHE_PATH", p)
        with pytest.raises(ValueError, match="expected a YAML list"):
            config.get_config()


# ---------------------------------------------------------------------------
# get_tag_config
# ---------------------------------------------------------------------------


class TestGetTagConfig:
    def test_returns_entry_when_found(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            result = config.get_tag_config("fxp")
        assert result["whiteboard_tag"] == "fxp"

    def test_returns_none_when_not_found(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            result = config.get_tag_config("nonexistent")
        assert result is None


class TestAllTags:
    def test_returns_every_whiteboard_tag_sorted(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            assert config.all_tags() == ["fxp", "fxpe"]

    def test_empty_when_no_config(self):
        with patch.object(config, "get_config", return_value=[]):
            assert config.all_tags() == []


# ---------------------------------------------------------------------------
# get_jira_project
# ---------------------------------------------------------------------------


class TestGetJiraProject:
    def test_returns_project_key(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            assert config.get_jira_project("fxp") == "FXP"

    def test_returns_none_for_unknown_tag(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            assert config.get_jira_project("unknown") is None


# ---------------------------------------------------------------------------
# get_linked_project_excludes
# ---------------------------------------------------------------------------


class TestGetLinkedProjectExcludes:
    def test_defaults_to_bzffx_when_unset(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            assert config.get_linked_project_excludes("fxp") == ["BZFFX"]

    def test_defaults_to_bzffx_for_unknown_tag(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            assert config.get_linked_project_excludes("unknown") == ["BZFFX"]

    def test_honours_explicit_empty_list(self):
        cfg = [{"whiteboard_tag": "bzffx",
                "parameters": {"jira_project_key": "BZFFX", "linked_project_excludes": []}}]
        with patch.object(config, "get_config", return_value=cfg):
            assert config.get_linked_project_excludes("bzffx") == []

    def test_honours_custom_list(self):
        cfg = [{"whiteboard_tag": "fxp",
                "parameters": {"jira_project_key": "FXP", "linked_project_excludes": ["BZFFX", "FOO"]}}]
        with patch.object(config, "get_config", return_value=cfg):
            assert config.get_linked_project_excludes("fxp") == ["BZFFX", "FOO"]


# ---------------------------------------------------------------------------
# get_steps
# ---------------------------------------------------------------------------


class TestGetSteps:
    def test_returns_steps_list(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            steps = config.get_steps("fxp")
        assert "update_issue_summary" in steps
        assert "maybe_update_issue_priority" in steps

    def test_returns_empty_for_unknown_tag(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            assert config.get_steps("nonexistent") == []

    def test_returns_empty_when_steps_absent(self):
        cfg = [{"whiteboard_tag": "bare", "parameters": {}}]
        with patch.object(config, "get_config", return_value=cfg):
            assert config.get_steps("bare") == []


# ---------------------------------------------------------------------------
# get_enabled_flags
# ---------------------------------------------------------------------------


class TestGetEnabledFlags:
    def test_maps_steps_to_flags(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            flags = config.get_enabled_flags("fxp")
        assert "summary" in flags
        assert "priority" in flags
        assert "whiteboard_labels" in flags

    def test_fallback_to_summary_and_whiteboard(self):
        """No recognised steps → fall back to {summary, whiteboard_labels}."""
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            flags = config.get_enabled_flags("fxpe")  # empty steps list
        assert flags == {"summary", "whiteboard_labels"}

    def test_fallback_for_unknown_tag(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            flags = config.get_enabled_flags("nonexistent")
        assert flags == {"summary", "whiteboard_labels"}

    def test_unknown_steps_ignored(self):
        cfg = [
            {
                "whiteboard_tag": "t",
                "parameters": {
                    "steps": {"existing": ["some_unknown_step", "update_issue_summary"]}
                },
            }
        ]
        with patch.object(config, "get_config", return_value=cfg):
            flags = config.get_enabled_flags("t")
        assert "summary" in flags
        # unknown step should not appear
        assert len(flags) == 1

    def test_dependencies_step_maps_to_flag(self):
        # JBI's combined step → the single 'dependencies' flag.
        cfg = [{"whiteboard_tag": "t",
                "parameters": {"steps": {"existing": ["sync_dependencies"]}}}]
        with patch.object(config, "get_config", return_value=cfg):
            assert config.get_enabled_flags("t") == {"dependencies"}

    def test_old_dependency_steps_are_gone(self):
        # The pre-merge step names are no longer recognised.
        assert "sync_dependencies" in config.STEP_TO_FLAG
        assert config.STEP_TO_FLAG["sync_dependencies"] == "dependencies"
        assert "sync_depends_on_links" not in config.STEP_TO_FLAG
        assert "sync_blocks_links" not in config.STEP_TO_FLAG

    def test_issue_type_step_maps_to_flag(self):
        # JBI's maybe_update_issue_type step (JBI PR #1363) → the 'type' flag.
        assert config.STEP_TO_FLAG["maybe_update_issue_type"] == "type"
        cfg = [{"whiteboard_tag": "t",
                "parameters": {"steps": {"existing": ["maybe_update_issue_type"]}}}]
        with patch.object(config, "get_config", return_value=cfg):
            assert config.get_enabled_flags("t") == {"type"}


# ---------------------------------------------------------------------------
# get_mappings
# ---------------------------------------------------------------------------


class TestGetMappings:
    def test_returns_default_maps_when_no_custom_mapping(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            mappings = config.get_mappings("fxp")
        assert mappings["priority_map"] == DEFAULT_PRIORITY_MAP
        assert mappings["severity_map"] == DEFAULT_SEVERITY_MAP
        assert mappings["status_map"] == DEFAULT_STATUS_MAP
        assert mappings["resolution_map"] == DEFAULT_RESOLUTION_MAP

    def test_returns_custom_maps_when_configured(self):
        custom_priority = {"P1": "Blocker", "P2": "Major"}
        cfg = [
            {
                "whiteboard_tag": "custom",
                "parameters": {
                    "jira_project_key": "CUS",
                    "priority_map": custom_priority,
                },
            }
        ]
        with patch.object(config, "get_config", return_value=cfg):
            mappings = config.get_mappings("custom")
        assert mappings["priority_map"] == custom_priority

    def test_returns_defaults_for_unknown_tag(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            mappings = config.get_mappings("unknown")
        assert mappings["priority_map"] == DEFAULT_PRIORITY_MAP

    def test_jira_components_defaults_when_absent(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            mappings = config.get_mappings("fxp")
        jc = mappings["jira_components"]
        assert jc["use_bug_component"] is True
        assert jc["use_bug_product"] is False
        assert jc["use_bug_component_with_product_prefix"] is False
        assert jc["set_custom_components"] == []
        assert jc["create_components"] is False

    def test_jira_components_reads_flags_from_config(self):
        cfg = [
            {
                "whiteboard_tag": "perf",
                "parameters": {
                    "jira_project_key": "PERF",
                    "jira_components": {
                        "use_bug_component": False,
                        "use_bug_component_with_product_prefix": True,
                        "create_components": True,
                    },
                },
            }
        ]
        with patch.object(config, "get_config", return_value=cfg):
            mappings = config.get_mappings("perf")
        jc = mappings["jira_components"]
        assert jc["use_bug_component"] is False
        assert jc["use_bug_component_with_product_prefix"] is True
        assert jc["create_components"] is True

    def test_jira_components_reads_set_custom_components(self):
        cfg = [
            {
                "whiteboard_tag": "dataplat",
                "parameters": {
                    "jira_project_key": "DP",
                    "jira_components": {
                        "set_custom_components": ["Data Platform Infrastructure"],
                    },
                },
            }
        ]
        with patch.object(config, "get_config", return_value=cfg):
            mappings = config.get_mappings("dataplat")
        assert mappings["jira_components"]["set_custom_components"] == [
            "Data Platform Infrastructure"
        ]

    def test_labels_brackets_defaults_to_no(self):
        with patch.object(config, "get_config", return_value=SAMPLE_CONFIG):
            mappings = config.get_mappings("fxp")
        assert mappings["labels_brackets"] == "no"

    def test_labels_brackets_reads_from_config(self):
        cfg = [
            {
                "whiteboard_tag": "both-tag",
                "parameters": {
                    "jira_project_key": "BT",
                    "labels_brackets": "both",
                },
            }
        ]
        with patch.object(config, "get_config", return_value=cfg):
            mappings = config.get_mappings("both-tag")
        assert mappings["labels_brackets"] == "both"


# ---------------------------------------------------------------------------
# _fetch_raw
# ---------------------------------------------------------------------------


class TestFetchRaw:
    def test_fetch_raw_calls_urlopen(self):
        mock_response = MagicMock()
        mock_response.read.return_value = b"yaml content"
        mock_response.__enter__ = lambda s: s
        mock_response.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_response):
            result = config._fetch_raw()
        assert result == "yaml content"

    def test_fetch_raw_at_a_commit_reads_that_commit(self):
        with patch("urllib.request.urlopen", return_value=_response(b"x")) as urlopen:
            config._fetch_raw(SHA)
        assert urlopen.call_args.args[0] == (
            f"https://raw.githubusercontent.com/mozilla/jira-bugzilla-integration/{SHA}"
            "/config/config.prod.yaml")


# ---------------------------------------------------------------------------
# The commit the config is read at
# ---------------------------------------------------------------------------

SHA = "0123456789abcdef0123456789abcdef01234567"


def _response(body: bytes):
    resp = MagicMock()
    resp.read.return_value = body
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


class TestFetchCommit:
    def test_returns_mains_sha(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        with patch("urllib.request.urlopen", return_value=_response(SHA.encode() + b"\n")) as urlopen:
            assert config._fetch_commit() == SHA
        req = urlopen.call_args.args[0]
        assert req.get_header("Accept") == "application/vnd.github.sha"
        assert req.get_header("Authorization") is None

    def test_sends_a_github_token_when_set(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "tok")
        with patch("urllib.request.urlopen", return_value=_response(SHA.encode())) as urlopen:
            config._fetch_commit()
        assert urlopen.call_args.args[0].get_header("Authorization") == "Bearer tok"

    def test_a_failed_lookup_gives_none(self):
        with patch("urllib.request.urlopen", side_effect=OSError("rate limited")):
            assert config._fetch_commit() is None

    def test_anything_but_a_sha_gives_none(self):
        with patch("urllib.request.urlopen", return_value=_response(b'{"message": "Not Found"}')):
            assert config._fetch_commit() is None


class TestConfigAtACommit:
    def test_a_fetch_reads_at_mains_commit_and_remembers_it(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config, "CACHE_PATH", tmp_path / "jbi_config.yaml")
        with patch.object(config, "_fetch_commit", return_value=SHA), \
                patch.object(config, "_fetch_raw", return_value=SAMPLE_YAML) as fetch:
            config.get_config()
        fetch.assert_called_once_with(SHA)
        assert (tmp_path / "jbi_config.commit").read_text() == SHA
        assert config._loaded == {"raw": SAMPLE_YAML, "commit": SHA}

    def test_a_fresh_cache_gives_the_commit_it_was_read_at(self, tmp_path, monkeypatch):
        p = tmp_path / "jbi_config.yaml"
        p.write_text(SAMPLE_YAML)
        (tmp_path / "jbi_config.commit").write_text(SHA)
        monkeypatch.setattr(config, "CACHE_PATH", p)
        config.get_config()
        assert config._loaded["commit"] == SHA

    def test_a_cache_from_before_commits_were_kept_has_none(self, tmp_path, monkeypatch):
        p = tmp_path / "jbi_config.yaml"
        p.write_text(SAMPLE_YAML)
        monkeypatch.setattr(config, "CACHE_PATH", p)
        config.get_config()
        assert config._loaded["commit"] is None

    def test_reading_main_clears_an_older_commit(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config, "CACHE_PATH", tmp_path / "jbi_config.yaml")
        (tmp_path / "jbi_config.commit").write_text(SHA)
        with patch.object(config, "_fetch_commit", return_value=None), \
                patch.object(config, "_fetch_raw", return_value=SAMPLE_YAML):
            config.get_config()
        assert config._cached_commit() is None


# ---------------------------------------------------------------------------
# describe_tag: the config as the drift report shows it
# ---------------------------------------------------------------------------

RAW = """\
---
# Action Config
- whiteboard_tag: addons
  parameters:
    jira_project_key: WEBEXT

- whiteboard_tag: fxp
  description: Performance Team
  parameters:
    jira_project_key: FXP
    linked_project_excludes: []
    priority_map:
      P1: Highest
    steps:
      existing:
        - update_issue_summary
        - maybe_update_issue_priority

# A comment above the next entry belongs to it.
- whiteboard_tag: "quoted"
  parameters:
    jira_project_key: Q
"""


class TestTagLines:
    def test_an_entry_runs_to_the_last_line_before_the_next(self):
        assert config._tag_lines(RAW, "addons") == (3, 5)

    def test_trailing_blank_lines_and_comments_are_left_out(self):
        assert config._tag_lines(RAW, "fxp") == (7, 17)

    def test_the_last_entry_runs_to_the_end(self):
        assert config._tag_lines(RAW, "quoted") == (20, 22)

    def test_an_unknown_tag_has_none(self):
        assert config._tag_lines(RAW, "fx") is None


class TestDescribeTag:
    @pytest.fixture
    def loaded(self, monkeypatch):
        monkeypatch.setattr(config, "get_config", lambda: yaml.safe_load(RAW))
        config._loaded.update(raw=RAW, commit=SHA)

    def test_links_to_the_tags_lines_at_the_commit_read(self, loaded):
        source = config.describe_tag("fxp")["source"]
        assert source == {
            "commit": SHA, "lines": [7, 17],
            "url": f"https://github.com/mozilla/jira-bugzilla-integration/blob/{SHA}"
                   "/config/config.prod.yaml#L7-L17",
            "defaults_url": f"https://github.com/mozilla/jira-bugzilla-integration/blob/{SHA}/jbi/models.py",
        }

    def test_without_a_commit_links_to_main_without_lines(self, loaded):
        config._loaded["commit"] = None
        source = config.describe_tag("fxp")["source"]
        assert source["url"] == ("https://github.com/mozilla/jira-bugzilla-integration/blob/main"
                                 "/config/config.prod.yaml")
        assert source["lines"] is None

    def test_says_what_the_tag_sets_and_what_is_jbis_default(self, loaded):
        d = config.describe_tag("fxp")
        assert d["description"] == "Performance Team"
        assert d["fields"] == ["priority", "summary"]
        assert d["steps"] == {"existing": ["update_issue_summary", "maybe_update_issue_priority"],
                              "new": None}
        assert d["source"]["defaults_url"] == (
            f"https://github.com/mozilla/jira-bugzilla-integration/blob/{SHA}/jbi/models.py")
        assert d["linked_project_excludes"] == {"value": [], "default": False}
        assert d["maps"]["priority"] == {"value": {"P1": "Highest"}, "default": False}
        assert d["maps"]["severity"]["default"] is True
        assert d["labels_brackets"] == {"value": "no", "default": True}

    def test_a_tag_with_no_steps_follows_jbis_defaults(self, loaded):
        d = config.describe_tag("addons")
        assert d["steps"] == {"existing": None, "new": None}
        assert d["fields"] == ["summary", "whiteboard_labels"]
        assert d["linked_project_excludes"] == {"value": ["BZFFX"], "default": True}

    def test_is_json_serialisable_with_string_keys(self, loaded, monkeypatch):
        import json
        cfg = [{"whiteboard_tag": "odd", "parameters": {"priority_map": {1: None}}}]
        monkeypatch.setattr(config, "get_config", lambda: cfg)
        d = config.describe_tag("odd")
        assert json.loads(json.dumps(d))["maps"]["priority"]["value"] == {"1": None}


class TestCompareSteps:
    def test_a_field_synced_for_existing_bugs_only(self):
        c = config.compare_steps(["create_issue"], ["update_issue_summary", "sync_whiteboard_labels"])
        assert c["existing_only"] == ["whiteboard_labels"]
        assert c["new_only"] == []

    def test_a_field_synced_for_new_bugs_only(self):
        c = config.compare_steps(["create_issue", "maybe_update_components"], ["update_issue_summary"])
        assert c["new_only"] == ["components"]

    def test_create_issue_covers_the_summary_and_type_for_a_new_bug(self):
        c = config.compare_steps(["create_issue"], ["update_issue_summary", "maybe_update_issue_type"])
        assert c["existing_only"] == []

    def test_without_create_issue_the_summary_is_a_mismatch(self):
        c = config.compare_steps(["add_link_to_jira"], ["update_issue_summary"])
        assert c["existing_only"] == ["summary"]

    def test_steps_that_sync_no_field_are_never_flagged(self):
        c = config.compare_steps(["create_issue", "add_link_to_jira"],
                                 ["update_issue_summary", "add_jira_comments_for_changes"])
        assert c["existing_only"] == [] and c["new_only"] == []

    def test_rows_say_which_kind_runs_each_step_and_what_it_syncs(self):
        c = config.compare_steps(["create_issue", "sync_dependencies"], ["sync_dependencies"])
        assert c["rows"] == [
            {"step": "create_issue", "field": None, "new": True, "existing": False},
            {"step": "sync_dependencies", "field": "dependencies", "new": True, "existing": True},
        ]

    def test_a_kind_left_to_jbis_defaults_is_unknown_and_never_flagged(self):
        c = config.compare_steps(None, ["update_issue_summary", "sync_whiteboard_labels"])
        assert c["existing_only"] == [] and c["new_only"] == []
        assert {r["new"] for r in c["rows"]} == {None}

    def test_describe_tag_records_the_comparison(self, monkeypatch):
        cfg = [{"whiteboard_tag": "x", "parameters": {"steps": {
            "new": ["create_issue"], "existing": ["update_issue_summary", "sync_keywords_labels"]}}}]
        monkeypatch.setattr(config, "get_config", lambda: cfg)
        assert config.describe_tag("x")["step_check"]["existing_only"] == ["keyword_labels"]

    def test_duplicates_are_not_flagged_as_a_new_bug_cannot_have_them(self):
        c = config.compare_steps(["create_issue"], ["update_issue_summary", "sync_duplicates"])
        assert c["existing_only"] == []

    def test_regressions_are_flagged_as_a_bug_can_be_filed_with_them(self):
        c = config.compare_steps(["create_issue"], ["update_issue_summary", "sync_regressions"])
        assert c["existing_only"] == ["regressions"]

    def test_a_field_create_issue_sets_says_so_for_a_new_bug(self):
        c = config.compare_steps(["create_issue"], ["update_issue_summary"])
        assert c["rows"][1] == {"step": "update_issue_summary", "field": "summary", "new": False,
                                "existing": True, "new_via": "create_issue"}


class TestDescribeTagComponents:
    def test_records_the_components_settings_and_which_are_jbis_defaults(self, monkeypatch):
        cfg = [{"whiteboard_tag": "x", "parameters": {"jira_components": {
            "set_custom_components": ["FOG Migration"]}}}]
        monkeypatch.setattr(config, "get_config", lambda: cfg)
        c = config.describe_tag("x")["components"]
        assert c["set_custom_components"] == {"value": ["FOG Migration"], "default": False}
        assert c["use_bug_component"] == {"value": True, "default": True}
        assert c["create_components"] == {"value": False, "default": True}
