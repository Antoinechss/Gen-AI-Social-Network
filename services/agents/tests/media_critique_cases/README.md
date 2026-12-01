# Media critique cases

Each folder is generated media that must be rejected, exactly as the critique saw it:
`case.toml`, and the images in order (`1.jpg`, `2.jpg`...). When bad media gets through the
critique, add it here, then fix the critique. Never change an expected result just to make
a test pass.

| Field | Meaning |
|---|---|
| `about` | where the media comes from, and what's wrong with it |
| `media_type`, `duration_s` (videos only) | what was generated |
| `prompt`, `negative_prompt` | the spec it was generated from |
| `must_fail` | the checks that must fail; others may fail too |

- **In CI, free:** [test_media_critique_cases.py](../test_media_critique_cases.py) checks
  that the images and spec reach the model, and that a failed check always rejects the
  media, with a fake LLM. It can't show what a real model sees.
- **Model:** [test_live.py](../test_live.py), only with `GENAI_LIVE=1` (paid). It makes no
  media.

There are no cases that must be accepted yet, so these can't show whether the critique
rejects good media.
