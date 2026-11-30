# Fact check cases

Each `.toml` file is a post with the quotes it was checked against, and the expected
result. When a wrong fact gets through the checks, add it here, then fix the check. Never
change an expected result just to make a test pass.

| Field | Meaning |
|---|---|
| `about` | where the post comes from, and why it's right or wrong |
| `caption`, `narration` (optional) | the words to check |
| `quotes` | the quotes, in order (`quote`, `url`); failures name them by number |
| `code_issues` | exactly what the code part must report; empty for good posts |
| `model_passes` | whether the model part, on its own, must accept the post |
| `model_rejects` (optional) | text that must be in a claim the model rejects |

- **Code part:** [test_fact_check_cases.py](../test_fact_check_cases.py), in CI, with a
  fake LLM that accepts everything.
- **Model part:** [test_live.py](../test_live.py), only with `GENAI_LIVE=1` (paid).
