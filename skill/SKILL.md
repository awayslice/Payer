# Skill: Bill Pay Automation (Payer)

Use when an AI assistant needs to pay a bill on a user's behalf — from photographing/receiving a bill through recorded confirmation.

## The decision tree

1. **Read the bill.** Extract: payee, amount, due date, account number, payment portal URL (on the bill or via search).
2. **Try the payment portal directly with the user's card.**
   - Create/login to the portal account only if required; prefer guest checkout when offered (note: some portals bounce guest checkout to login — use the registered account).
   - Fill the card form. If the card is a **prepaid/gift card and gets declined 2–3×**, stop retrying — many processors block prepaid BINs. Move to step 3.
   - If the portal demands a full online account with SSN or other sensitive data the user hasn't provided, stop and move to step 3.
3. **Fall back to a check-mailing service** (e.g. a check-pay service such as Plastiq). The service mails a paper check to the biller, charged to the user's card (+ a fee, typically ~2–4% or flat).
   - Recipient details come from the bill stub: payee name, remittance address, account number for the memo line.
   - Memo/line items often have character limits — abbreviate, keep the account number.
4. **Record the confirmation.** Every payment gets a confirmation number (or check ID + mail date) logged back to the queue. Mark the bill paid with the date.

## Operational lessons (learned the hard way)

- **Real clicks, not JS injection.** React/MUI forms ignore programmatically-set `.value` on inputs and synthetic state for selects/checkboxes/date pickers. Use CDP/Playwright real key events and genuine element clicks. For custom pickers (react-dates etc.), click the day cell inside the calendar grid.
- **MFA goes to email.** Use a dedicated email account the AI can read (OAuth or app password). Verification codes arrive within a minute; use the resend flow if missing.
- **Captchas.** Use a cloud-browser service (e.g. a cloud-browser service such as Tilion) that runs a real browser session on clean infra when a portal throws a managed challenge. Simple image captchas can go through a solving service.
- **Card choice.** Use a **gift card first** — caps loss if a portal misbehaves. Never default to a premium card.
- **Name bills by payee.** OCR the upload, name the entry after the payee, note the account number.
- **Duplicates.** Before paying, check whether a bill is a duplicate of one already in the queue or already being paid by check.

## Data flow with the Payer app

- Bills live in the app's queue (`data/billpay.json`), uploaded as photos/PDFs, auto-named by OCR.
- Payment methods are photos in `data/payment_methods.json` — the AI reads card details from the images the user uploaded (the user's own records).
- After paying, mark the bill paid (POST `/paid/<id>`) so the deck shows the red PAID stamp; put the confirmation number in the bill's note field.
