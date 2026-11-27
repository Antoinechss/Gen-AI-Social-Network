from pathlib import Path

import pytest
from pydantic import ValidationError

from genai_social.agents.llm_models import load_llm_model_map
from tests.helpers import FACELESS

REPO_CONFIG = Path(__file__).resolve().parent.parent / "config" / "llm_models.toml"


def test_repo_config_resolves_every_tier_for_the_default_profile() -> None:
    models = load_llm_model_map(REPO_CONFIG)
    profile = FACELESS.core.llm_profile
    resolved = {
        tier: models.model_for(profile, tier) for tier in ("frontier", "mid", "cheap")
    }
    assert all(resolved.values())
    assert len(set(resolved.values())) == 3


def test_env_var_overrides_config_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "models.toml"
    config.write_text('[profiles.lux]\nfrontier = "a"\nmid = "b"\ncheap = "c"\n')
    monkeypatch.setenv("GENAI_LLM_MODELS", str(config))

    assert load_llm_model_map().model_for("lux", "mid") == "b"


def test_unknown_profile_is_a_clear_error() -> None:
    with pytest.raises(
        ValueError, match="unknown llm_profile 'nope' \\(known: default\\)"
    ):
        load_llm_model_map(REPO_CONFIG).model_for("nope", "cheap")


def test_profile_missing_a_tier_is_rejected(tmp_path: Path) -> None:
    config = tmp_path / "models.toml"
    config.write_text('[profiles.default]\nfrontier = "a"\nmid = "b"\n')
    with pytest.raises(ValidationError, match="cheap"):
        load_llm_model_map(config)


def test_default_path_does_not_depend_on_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GENAI_LLM_MODELS", raising=False)
    monkeypatch.chdir(tmp_path)
    assert load_llm_model_map().model_for("default", "cheap") == "agents-cheap"
