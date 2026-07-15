# Data Dictionary — LedgerLens

All monetary values are stored as **integer cents** (minor units), parsed with `Decimal` —
floats never touch money. Amounts are formatted client-side using the statement's currency.

## Canonical transaction record (`Transaction`)

| Field | Type | Source | Transformation |
|---|---|---|---|
| `txn_id` | string | generated | 12-hex UUID fragment, stable for the session |
| `date` | ISO date | PDF/CSV | Multi-format parsing; DD/MM vs MM/DD resolved by trying both and keeping the parse that is chronological and within the statement period; newest-first statements reversed to chronological |
| `description_raw` | string | PDF/CSV | **RAM only — excluded from every API payload, log, and LLM call after extraction** |
| `description` | string | derived | `description_raw` passed through the PII masker (accounts → `ACCT-****1234`, Luhn-valid cards → `CARD-****…`, IBANs, emails, phones, holder name) |
| `merchant_key` | string | derived | Uppercased description, digits/reference tokens/noise words stripped — the grouping key for recurring/duplicate detection and categorisation dedupe |
| `amount_cents` | int | PDF/CSV | Signed canonical amount, **credit (money in) positive**; parsed from `1,234.56` / `1.234,56` / `(123.45)` / `123.45 CR/DR` / currency symbols |
| `debit_cents` / `credit_cents` | int/null | PDF/CSV | Positive magnitudes; for single-signed-column CSVs, derived via the LLM-mapped sign convention |
| `balance_cents` | int/null | PDF/CSV | Printed running balance when the statement has one |
| `reference` | string/null | PDF/CSV | Masked |
| `category` | enum | derived | One of the 11 required categories (below) |
| `category_source` | enum | derived | `rule` (regex tier) / `llm` (Claude tier) / `user` (manual override) / `none` |
| `category_reason` | string | derived | Explainability string shown in the UI tooltip, e.g. `matched rule 'NETFLIX'` |
| `confidence` | float | derived | 1.0 for rules and user overrides; model-reported for LLM tier |
| `flags` | string[] | derived | `balance_mismatch` (row failed continuity check), `failed_or_returned` |

## Statement metadata (`StatementMeta`)

| Field | Type | Source | Transformation |
|---|---|---|---|
| `statement_type` | enum | LLM extraction / column map | `bank_account` / `credit_card` / `unknown` — switches sign semantics, disables savings-rate & salary analyses for cards, disables the sign-flip self-heal |
| `bank_name`, `account_holder`, `account_number` | string/null | PDF header | Holder → initials; account number → last 4 only. Raw values never serialized |
| `currency` | ISO 4217 | extraction | Uppercased 3-letter code |
| `period_start/end` | ISO date | extraction | Falls back to min/max transaction dates |
| `opening/closing_balance_cents` | int/null | extraction | Drives reconciliation |
| `file_destroyed_at` | timestamp | pipeline | Set the moment the uploaded bytes are dropped (shown as a UI badge) |

## Categorisation (how categories are assigned)

Fixed category set: **Income, Groceries, Utilities, Transport, Dining, Subscriptions,
Loan Payments, Fees, Transfers, Cash Withdrawals, Others.**

1. **Tier 1 — rules** (`rules.py`): ~70 ordered regex rules with direction constraints
   (e.g. `SALARY|PAYROLL` credit-only → Income; `ATM FEE` before the generic `ATM` rule so it
   lands in Fees). Resolves 60–75% of rows instantly with confidence 1.0. Measured accuracy on a
   200-row labelled fixture: **asserted ≥ 90% in the test suite** (`TC-CAT-03`).
2. **Tier 2 — Claude**: unresolved rows deduped by `merchant_key` (≈200 txns → 30–50 merchants),
   classified in one structured-output call, enum-constrained, masked descriptions only.
3. **Tier 3 — cache**: merchant → category memoised in-process.
4. **Guard**: deterministic sign-consistency check — a debit can never be Income; a credit can
   never be Cash Withdrawals.
5. **User override**: inline recategorise in the UI (`category_source=user`), insights recompute
   immediately.

## Derived analytics (definitions)

| Metric | Definition |
|---|---|
| `income` (monthly) | Sum of **Income-category credits** only — refunds and transfers-in are reported separately as `other_inflows`, so the savings rate is never inflated |
| `expenses` (monthly) | Sum of debits **excluding Transfers** (moving your own money isn't spending) |
| `savings_rate` | `(income − expenses) / income`; `null` when income = 0 or statement is a credit card |
| `cash-flow view` | Per month: opening, closing, inflows (all credits), outflows (all debits), net; cross-month continuity asserted (`closing(m) == opening(m+1)`) |
| `recurring` | Merchant with ≥2 occurrences, amounts within ±20% of the median, gaps fitting a cadence band (weekly 6–8d, biweekly 13–16d, monthly 27–34d, quarterly 85–95d, annual 355–375d) |
| `spikes` | ≥4 months: category-month > median + 1.5×IQR of other months; 2–3 months: > 1.75× mean of other months; single-month statements: transaction outliers via modified z-score (0.6745·\|x−median\|/MAD > 3.5, ≥ p95) |
| `duplicate_charge` | Same merchant + same amount within 3 days, excluding pairs matching that merchant's detected cadence |
| `hidden_fees` | Fees category ∪ fee-keyword sweep; "avoidable" = ATM/late/overdraft/foreign-exchange |
| `failed_transaction` | Reversal pairs (debit → equal credit, same merchant, ≤3 days) + dishonour/bounce keywords |
| `salary_consistency` | Largest weekly/biweekly/monthly recurring **Income-classified** credit; months present/missing, pay-day drift, amount variance |
| `cash_heavy` | Cash Withdrawals > 25% of any month's expenses, or a rising share across ≥3 months |
| `loan_affordability` | max repayment = 40% DTI × median monthly income − existing monthly loan payments; illustrative principal `P = EMI·(1−(1+r)^−n)/r` (sliders in UI) |
| `saving levers` | Deterministic: monthly subscription total, avoidable fees, duplicate refunds, dining delta vs median month, untracked cash — Claude only phrases them |
