"""Tests never load services/agents/.env, nor do the processes they start: whatever it
enables, they can't make paid calls or see real keys. Only the opt-in live test
(tests/test_live.py, GENAI_LIVE=1) reads it, into Settings only.

Never put a value that could be a real key in an `assert` comparison: pytest prints
both sides when it fails. Compare first, then assert the boolean.

Pytest also prints the arguments of failing functions, so keys must stay SecretStr
(test_keys_never_reach_the_most_detailed_pytest_report). As a second barrier, live runs
only print plain tracebacks, with no arguments or locals.

The environment must be set before anything else is imported.
"""

import os

PROVIDER_KEYS = (
    "ANTHROPIC_API_KEY",
    "FAL_KEY",
    "REPLICATE_API_TOKEN",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)

os.environ["GENAI_ENV_FILE"] = os.devnull
os.environ["PYTHON_DOTENV_DISABLED"] = "1"  # load_dotenv() does nothing
os.environ["LITELLM_MODE"] = "PRODUCTION"  # so LiteLLM doesn't even call it
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
for name in ("GENAI_LLM_BACKEND", "GENAI_MEDIA_BACKEND", "GENAI_EMBEDDER_BACKEND"):
    os.environ[name] = "fake"
# A stand-in for the style LoRA's weights URL (the real one is never in the repository): the
# spawn style is the LoRA, and refuses to start without one.
os.environ["GENAI_STYLE_LORA_URL"] = "https://example.invalid/test-style.safetensors"
os.environ["GENAI_MEDIA_STORAGE"] = "local"  # the S3 tests ask for s3 themselves
for name in ("GENAI_CLOUDFLARE_ZONE_ID", "GENAI_CLOUDFLARE_API_TOKEN"):
    os.environ.pop(name, None)
if os.environ.get("GENAI_LIVE") != "1":
    for name in (*PROVIDER_KEYS, "LANGFUSE_HOST"):
        os.environ.pop(name, None)

import pytest


def pytest_configure(config: pytest.Config) -> None:
    if os.environ.get("GENAI_LIVE") == "1":
        config.option.tbstyle = "native"
        config.option.showlocals = False


@pytest.fixture(autouse=True)
def no_provider_keys_in_the_environment() -> None:
    """Fail, by name only, if something put a real key back in the environment."""
    if os.environ.get("GENAI_LIVE") == "1":
        return
    present = [name for name in PROVIDER_KEYS if name in os.environ]
    if present:
        pytest.fail(f"provider keys in the environment: {present}", pytrace=False)
