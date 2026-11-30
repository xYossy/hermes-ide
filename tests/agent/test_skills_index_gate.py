"""Tests for the skills.inject_index config gate."""
import pytest

from agent.prompt_builder import (
    _build_skills_system_prompt_inner,
    _skills_index_enabled,
    clear_skills_system_prompt_cache,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    clear_skills_system_prompt_cache(clear_snapshot=True)
    yield
    clear_skills_system_prompt_cache(clear_snapshot=True)


def _make_skills_dir(tmp_path):
    skill_dir = tmp_path / "skills" / "tools" / "my-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: my-skill\ndescription: A skill\n---\n"
    )
    return tmp_path / "skills"


def test_false_disables_index(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    skills_dir = _make_skills_dir(tmp_path)

    monkeypatch.setattr(
        "agent.prompt_builder._config_readonly",
        lambda what: {"skills": {"inject_index": False}},
    )
    assert _skills_index_enabled() is False

    result = _build_skills_system_prompt_inner(
        skills_dir, [], None, None, None, []
    )
    assert result == ""


def test_true_keeps_index(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    skills_dir = _make_skills_dir(tmp_path)

    monkeypatch.setattr(
        "agent.prompt_builder._config_readonly",
        lambda what: {},
    )
    assert _skills_index_enabled() is True
    result = _build_skills_system_prompt_inner(
        skills_dir, [], None, None, None, []
    )
    assert "## Skills" in result
    assert "my-skill" in result


def test_true_explicit(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    skills_dir = _make_skills_dir(tmp_path)

    monkeypatch.setattr(
        "agent.prompt_builder._config_readonly",
        lambda what: {"skills": {"inject_index": True}},
    )
    assert _skills_index_enabled() is True
    result = _build_skills_system_prompt_inner(
        skills_dir, [], None, None, None, []
    )
    assert "## Skills" in result
    assert "my-skill" in result


def test_no_cache_bleed(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    skills_dir = _make_skills_dir(tmp_path)

    # True first
    monkeypatch.setattr(
        "agent.prompt_builder._config_readonly",
        lambda what: {"skills": {"inject_index": True}},
    )
    first = _build_skills_system_prompt_inner(
        skills_dir, [], None, None, None, []
    )
    assert "## Skills" in first

    # Then False, same args
    monkeypatch.setattr(
        "agent.prompt_builder._config_readonly",
        lambda what: {"skills": {"inject_index": False}},
    )
    second = _build_skills_system_prompt_inner(
        skills_dir, [], None, None, None, []
    )
    assert second == ""