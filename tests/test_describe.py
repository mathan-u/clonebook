from __future__ import annotations

import time

from clonebook.describe import describe, github_description, readme_summary


def test_readme_skips_noise(tmp_path):
    (tmp_path / "README.md").write_text(
        '# Title\n\n[![ci](x)](y)\n<p align="center"><img src=x></p>\n\nA [fast](u) tool for **things**.\n'
    )
    assert readme_summary(tmp_path) == "A fast tool for things."


def test_readme_skips_fences_tables_rst_and_joins_lines(tmp_path):
    (tmp_path / "readme.rst").write_text(
        "Title\n=====\n\n```\ncode here\n\nmore code\n```\n\n| a | b |\n|---|---|\n\n"
        "Uses `foo` and\n__bar__ _baz_.\n\nSecond paragraph.\n"
    )
    assert readme_summary(tmp_path) == "Uses foo and bar baz."


def test_readme_missing_returns_empty(tmp_path):
    assert readme_summary(tmp_path) == ""


def test_readme_truncates_on_word_boundary(tmp_path):
    (tmp_path / "README.md").write_text("alpha beta gamma delta epsilon\n")
    out = readme_summary(tmp_path, max_chars=13)
    assert out == "alpha beta…"


def test_github_errors_fall_back_to_readme(tmp_path):
    def boom(url):
        raise OSError("HTTP 403 rate limited")

    (tmp_path / "README.md").write_text("Does stuff.")
    assert github_description("github.com/o/r", {}, fetch=boom) is None
    assert describe(tmp_path, "github.com/o/r", {}, offline=False, fetch=boom) == ("Does stuff.", "readme")
    assert describe(tmp_path, "github.com/o/r", {}, offline=True) == ("Does stuff.", "readme")


def test_github_used_when_available(tmp_path):
    fetch = lambda url: {"description": "Agent thing", "topics": ["ai"]}
    assert describe(tmp_path, "github.com/o/r", {}, False, fetch) == ("Agent thing · topics: ai", "github")


def test_github_url_and_no_topics():
    urls = []

    def fetch(url):
        urls.append(url)
        return {"description": "Plain", "topics": []}

    assert github_description("github.com/o/r", {}, fetch=fetch) == "Plain"
    assert urls == ["https://api.github.com/repos/o/r"]


def test_topics_without_description_is_none():
    fetch = lambda url: {"description": None, "topics": ["ai"]}
    assert github_description("github.com/o/r", {}, fetch=fetch) is None


def test_cache_hit_avoids_fetch():
    cache = {"github.com/o/r": {"t": time.time(), "v": "cached"}}

    def fetch(url):
        raise AssertionError("should not fetch")

    assert github_description("github.com/o/r", cache, fetch=fetch) == "cached"


def test_stale_cache_refetches():
    cache = {"github.com/o/r": {"t": time.time() - 8 * 86400, "v": "old"}}
    assert github_description("github.com/o/r", cache, fetch=lambda u: {"description": "new"}) == "new"
    assert cache["github.com/o/r"]["v"] == "new"


def test_miss_is_cached():
    calls = []

    def fetch(url):
        calls.append(url)
        raise OSError("nope")

    cache = {}
    assert github_description("github.com/o/r", cache, fetch=fetch) is None
    assert github_description("github.com/o/r", cache, fetch=fetch) is None
    assert len(calls) == 1
    assert cache["github.com/o/r"]["v"] is None


def test_non_github_never_fetches():
    def fetch(url):
        raise AssertionError("should not fetch")

    assert github_description("gitlab.com/o/r", {}, fetch=fetch) is None
    assert github_description(None, {}, fetch=fetch) is None


def test_offline_does_not_fetch_or_touch_cache():
    cache = {}

    def fetch(url):
        raise AssertionError("should not fetch")

    assert github_description("github.com/o/r", cache, offline=True, fetch=fetch) is None
    assert cache == {}


def test_describe_empty(tmp_path):
    assert describe(tmp_path, None, {}, offline=True) == ("", "")
