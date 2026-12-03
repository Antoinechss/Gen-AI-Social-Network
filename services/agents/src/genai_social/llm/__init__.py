"""Real model providers: LiteLLM (Claude), the local embedder, budgets and tracing.

Keys stay SecretStr everywhere and are unwrapped only inside the expression that needs
the value: never in a variable or a parameter of ours, which tracebacks with arguments
or locals (pytest, error reporters) would print.

Import LiteLLM only from this package's modules: the settings below must be in place
before it is first imported, and a package's __init__ always runs before its modules.
"""

import os

# In its default "DEV" mode, importing LiteLLM loads the nearest .env (ours, with every
# provider key) into os.environ. Forced, not a default: keys must only go through
# Settings, to the one client that needs each.
os.environ["LITELLM_MODE"] = "PRODUCTION"
# Use the price list shipped with LiteLLM: no download at import, and prices only
# change with the locked version.
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
