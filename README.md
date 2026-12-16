# Payer

**Bills made painless.** A self-hosted bill-pay app with an iOS-feeling swipe deck — and an AI playbook that lets your AI assistant actually pay the bills for you.

![Payer](static/logo_signin.png)

## What to know before you start

Payer is experimental software that hands real financial actions to an AI. That's powerful, so build in your own guardrails:

- **Start with a gift card**, not your real credit card — load it with only what you'd comfortably lose. It's the single best protection against something going wrong.
- **Review every payment.** The app records confirmation numbers; check them against your statements.
- **Your AI acts with the access you give it.** An email inbox and a payment method is all it needs — scope both deliberately.
- **Bills are paid by real services** (portals, check-mailing). Their fees and errors are yours to catch.

This is a tool for people who understand what their AI is doing. If that's not you yet, watch it work on a few small bills before trusting it with bigger ones.

## What it is

- **Snap a pic of a bill** — it's auto-named by payee (built-in OCR) and lands in a vertical swipe deck with real flywheel momentum, a whisper detent, and a drum effect where neighbors shrink and recede behind the front card.
- **Pay with confidence** — mark bills paid (red PAID stamp), record confirmations, keep everything on one dark, fast page.
- **Household-ready** — add bill payers (spouse, roommate) via private invite links. They get their own password and share the same queue and payment methods.
- **AI-ready** — the included skill (`skill/`) teaches any AI assistant how to pay bills end-to-end: portal → card first → check-mailing fallback.

## Quick start

```bash
python3 server.py
```

That's it. No dependencies beyond the Python standard library (Python 3.10+; `tesseract` optional for auto-labeling).

On first run Payer prints a generated admin password (or set your own first: `PAYER_PW=mysecret python3 server.py`). Open `http://127.0.0.1:3810`, sign in, and you're up.

Environment variables:

| Var | Default | Purpose |
|---|---|---|
| `PORT` | `3810` | HTTP port |
| `PAYER_PW` | generated | Admin password on first run (stored hashed-free in `data/share.json`) |

## Hosting for the household

Any always-on box works — a Mac mini, a VPS, a NAS. To give family members a private URL without opening ports, use a Tailscale funnel:

```bash
tailscale serve --bg --https=443 http://127.0.0.1:3810
tailscale funnel --bg --https=443 http://127.0.0.1:3810
```

Every device in your tailnet (and anyone you share the funnel link with) gets HTTPS at `https://yourhost.your-tailnet.ts.net`.

## First-time setup (recommended)

1. **Add a payment method — use a gift card, not your real credit card.** The AI pays with what you give it; a gift card caps your loss if something goes wrong.
2. **Give your AI an email address.** Biller sign-ups and verification codes go to email; the AI needs inbox access.
3. **Drop in your first bill.** Snap a pic — the AI takes it from there.

## Data

Everything lives in `data/` (created on first run, gitignored):

| File | Shape |
|---|---|
| `billpay.json` | `[{"id": 1731234567890, "name": "Electric Bill", "stored": "1731234567890.jpg", "img": true, "note": "Electric Bill", "date": "Dec 16, 2026", "size": "412 KB", "paid": true, "paidinfo": "Dec 16, 2026"}]` |
| `payment_methods.json` | `[{"id": 1731234599999, "name": "visa gift.jpg", "stored": "pm1731234599999.jpg"}]` |
| `users.json` | `[{"id": 1731234511111, "name": "Sam", "key": "AbC12xYz34", "pwhash": "<sha256>"}]` |
| `billpay/` | uploaded bill images/PDFs |
| `share.json` | `{"pw": "<admin password>"}` |
| `.session_secret` | HMAC key for session cookies (auto-generated) |

## The AI playbook (`skill/`)

See [`skill/SKILL.md`](skill/SKILL.md) — a drop-in skill for AI agents (Hermes, Claude, etc.) covering:

- The decision tree: biller portal → gift/credit card first → check-mailing service fallback
- Portal automation lessons: real simulated clicks/keystrokes (React ignores injected values), MFA codes via a dedicated email inbox, captcha handling via a cloud-browser service
- House rules: gift card first, confirmation numbers always recorded, bills named by payee

## Security model

- One admin password (chosen or generated at first run) — full access
- Bill payers get a **private invite link + a starting password you create**; they can change it only by entering the current one
- Sessions are HMAC-signed cookies; secrets never leave the server

## License

MIT — see [LICENSE](LICENSE).
