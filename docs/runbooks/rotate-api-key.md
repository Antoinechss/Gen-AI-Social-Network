# Replace an API key

Do this if a key may have been seen by anyone else, including in a log, a chat or a
screenshot. **Never paste a key into a chat, issue, commit or command.** Claude must not
see it or open `.env`: do these steps yourself.

If it may have leaked, **revoke it first** (step 4), even if that breaks the stack until
you're done.

1. **Create the new key** on the provider's site. Give it a spending limit if you can.
2. **Replace it** with a text editor, everywhere it's used:

   | Key | Where |
   |---|---|
   | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `LANGFUSE_*` | `services/agents/.env` |
   | the same, for live tests on GitHub | secrets named `LIVE_...` |
   | `FAL_KEY`, `REPLICATE_API_TOKEN` (never on GitHub) | `services/agents/.env` |
   | `ANTHROPIC_API_KEY`, for Claude on GitHub | secret with that name |
   | `GENAI_ADMIN_TOKEN` | `services/agents/.env` (new value: `openssl rand -hex 32`) |
   | `API_JWT_SECRET` | `services/api/.env` (new value: `openssl rand -hex 32`) |

   For GitHub, use **Settings > Secrets and variables > Actions**, or `gh secret set NAME`,
   which asks for the value without showing it. Use a different key for each place, so
   that you can replace one without the others.
3. **Restart the stack** ([stack.md](stack.md)). It names any missing key, without showing
   it, but it can't tell whether a key is valid. The live smoke test can (paid, well under
   EUR 0.05): see "Live tests" in the [agents README](../../services/agents/README.md).
4. **Revoke the old key** on the provider's site. Deleting it from a file doesn't revoke it.
5. **Check the provider's usage** for calls you don't recognise, and the Costs page.

A new `GENAI_ADMIN_TOKEN` logs you out of the admin tool. A new `API_JWT_SECRET` makes
current access tokens invalid, but the app gets new ones with its refresh token.

If a key was ever committed, revoking it is what matters. It stays in the Git history.
