# Demo Script — 5 minutes, strictly timed

_Each beat maps to a rubric line. Every team member owns a beat (judges may quiz anyone).
Rehearse once end-to-end with a never-seen statement and measure upload-to-dashboard wall-clock._

## Pre-demo checklist (T-15 minutes)

- [ ] Hit the deployed `/api/health` every few minutes (keep-warm; avoids a cold start on stage)
- [ ] Start the identical Docker image on the presenter laptop (`docker run -p 8000:8000 -e ANTHROPIC_API_KEY=… ledgerlens`) — rehearsed hot-standby
- [ ] Phone hotspot ready as network fallback
- [ ] If the API is slow that day: flip `FALLBACK_MODEL` / `ANTHROPIC_MODEL` env var and redeploy via the deploy hook

## 0:00–0:35 — Live upload (Member A) · _rubric: live upload, Privacy_

Take the judge's statement and **start the upload immediately** — extraction runs behind the
narration, not instead of it. While dropping the file, say the consent line:

> "Your file is processed in memory, sent once over TLS to the AI model to be read, masked
> before anything is shown or stored — and you'll watch me delete it at the end."

Point at the unchecked "Save my analysis" opt-in and the privacy explainer. If a password modal
appears: "bank statements are often encrypted — we handle that; would you type your password?"
The staged progress narrates itself ("Extracting… 142 transactions found… Validating…").

## 0:35–1:35 — Dashboard sweep (Member B) · _rubric: categorisation + insights, Accuracy, UX_

- "Original file deleted at HH:MM" badge.
- KPI tiles with month-over-month arrows; the **Data-Quality pill**: "every number reconciles
  against the statement's own running balance — to the cent" (or honestly: "this statement has
  no running balance, so we say *not verifiable* rather than pretend").
- Cash-flow chart → category donut → click **Dining** → table filters.
- Hover a category chip: "matched rule 'NETFLIX' → Subscriptions — explainable AI, and our
  measured accuracy on a 200-row labelled set is asserted in CI."
- Recategorise one row inline → insights recompute instantly ("you stay in control; the numbers
  follow").

## 1:35–2:00 — Natural-language summary (Member B) · _rubric: NL summary, Insight Quality_

Point at the verified badge: "the model writes the prose; pandas writes every number — a
verifier proves each figure against the computed facts before you ever see it."

## 2:00–3:30 — Chatbot, 3+ judge questions (Member C) · _rubric: chatbot live, AI Integration_

Invite judges to ask. Suggested chips seed the likely three:
1. **"How much did I spend on Uber?"** — tool chip appears ("Searched transactions — N matches"),
   answer cites the server-computed total; expand **Sources** to show the exact rows: "every
   answer is auditable."
2. **"What subscriptions do I have?"** — recurring list with cadence and next expected date.
3. **"Did my salary come in every month?"** — salary-consistency verdict.

Take at least one unscripted question. If it's unanswerable, the bot says "that's not in your
statement data" — "it refuses rather than invents."

## 3:30–4:15 — Watchlist + bonus wall (Member A) · _rubric: Insight Quality, AI breadth_

Duplicate-charge pair with dates ("usually refundable"), hidden-fees total, a linked reversal
pair, the cash-heavy gauge, then the **loan affordability sliders** (rate/term → max borrowing,
"illustrative, 40% debt-to-income rule") and one personalised saving suggestion with its exact
computed amount.

## 4:15–5:00 — Privacy close (Member C) · _rubric: PII masking, Privacy Design_

Masked account chip → Privacy-Mode blur toggle → PII panel ("2 account numbers, 14 card
fragments, 1 name masked — before the UI, the logs, or any AI call after extraction sees them")
→ "Storage: off" pill → click **Delete my data now** on the judge's session, live.

Closing line: "Ephemeral by default, masked everywhere, grounded numbers only — and it deployed
through the GitHub Actions pipeline you can open right now."

## Q&A one-liners (any member may be asked)

- **"So the AI saw my raw PDF?"** — "Once, over TLS, to read it — Anthropic doesn't train on API
  data, we persist nothing, and you watched the delete. Every other AI call gets masked data."
- **"How do you know the numbers are right?"** — "Three layers: balance reconciliation to the
  cent, a numeric verifier on the summary, and the chatbot can only cite tool results computed
  in pandas."
- **"What did AI build vs you?"** — point at the AI Usage Log: embedded AI (5 runtime uses) vs
  build tooling (architecture judge-panel, code, tests), all recorded contemporaneously.
- **"What happens with a statement format you've never seen?"** — "That's the design center:
  Claude reads anything (including scans), then everything is validated against the statement's
  own balances, and anything unverifiable is labelled honestly."

## Rehearsed fallbacks

| Failure | Response |
|---|---|
| Render cold/down | Laptop hot-standby (same image) on localhost |
| Venue Wi-Fi | Phone hotspot |
| Model latency spike | `ANTHROPIC_MODEL`/`FALLBACK_MODEL` env flip; dashboard + insights are pure pandas and render regardless; summary falls back to the verified template |
| Judge's PDF is a photo/scan | Native-PDF vision handles it; worst case partial-results mode with honest per-row flags |
| Judge spots a miscategorised row | "Fair — hover the why-tooltip, and watch me fix it" → inline recategorise, instant recompute; cite measured accuracy |
