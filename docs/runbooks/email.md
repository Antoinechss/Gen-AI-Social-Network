# Email (Resend)

Genials sends a few plain emails from `no-reply@genialsocial.app`: a code to confirm an
address, a code to reset a password, a code for a new address and short warnings
([ADR 0060](../decisions/0060-confirmed-emails-and-account-recovery.md)). They go through
Resend. Without these steps the API runs with `API_EMAIL_BACKEND=fake`: it sends nothing, so
**no code ever arrives**. Do them before the accounts release is deployed. Never paste the
API key into a chat, issue or command; Claude must not see it.

## 1. At Resend

1. Make an account (the free plan is enough for the alpha: about 100 emails a day and 3,000
   a month, which `API_EMAIL_DAILY_CAP` will respect; check the current limits on their
   pricing page).
2. **Domains > Add domain**: `genialsocial.app`, region **Ireland (eu-west-1)**, the server
   being in the EU.
3. Resend shows the DNS records to add. **Copy the exact names and values from its page**:
   the values are made for your domain. What to expect (names as of today):

   | Type | Name | Value | Why |
   |---|---|---|---|
   | TXT | `resend._domainkey` | `p=...` (long) | DKIM: proves the email is ours |
   | MX | `send` | `feedback-smtp.eu-west-1.amazonses.com`, priority 10 | bounces come back to Resend |
   | TXT | `send` | `v=spf1 include:amazonses.com ~all` | SPF: who may send |

   You add one more, which Resend recommends:

   | Type | Name | Value |
   |---|---|---|
   | TXT | `_dmarc` | `v=DMARC1; p=none; rua=mailto:<an address you read>` |

   `p=none` only watches; move to `quarantine` after a few weeks of clean reports.
4. **In Cloudflare** (DNS for `genialsocial.app`): add them as **DNS only** (grey cloud),
   never proxied. They are on `resend._domainkey` and `send`, so they don't touch the
   `api` record or any mail you already receive on the main domain.
5. Back in Resend, **Verify**. It can take a few minutes. Check from your computer:

   ```sh
   dig +short TXT resend._domainkey.genialsocial.app
   dig +short MX send.genialsocial.app
   ```
6. In the domain's settings, **turn off open tracking and click tracking**: our emails have
   no links and track nothing.
7. **API Keys > Create**: permission **Sending access**, limited to `genialsocial.app`.
   Copy it once.

## 2. On the server

Edit `/opt/genial/.env` yourself (a text editor, not a command with the key in it):

```text
API_EMAIL_BACKEND=resend
API_RESEND_API_KEY=<the key>
```

(`API_EMAIL_FROM` stays empty: the sender is then `Genials <no-reply@genialsocial.app>`.)

Then deploy the current commit again ([alpha-hosting.md](alpha-hosting.md)), and sign up a
test account with an address you own: the code arrives within seconds. If it doesn't,
`./compose.sh logs --since 10m api` says that a send failed (never the address or the code),
and Resend's **Emails** page says what it did with it.

**Only then turn the rule on**: add `API_REQUIRE_CONFIRMED_EMAIL=true` to `/opt/genial/.env` and
deploy again. It is off until you do, so that a server whose email doesn't work yet never keeps
new people from commenting, nor deletes their account after 48 hours for a code that never came.
The 7 accounts that exist today are reminded, never refused, either way.

## 3. Locally

Nothing to set up: `scripts/dev-up.sh` runs the API with the fake sender, which logs each
email, code included, in the API's log (`API_EMAIL_LOG_FAKE=true`). Tests read the fake's
outbox. Never turn that setting on on a server.

## What Resend sees

The address and text of every email we send, so also each code. The privacy policy says so.
We keep no copy of the text, only a count and a keyed hash of the address.
