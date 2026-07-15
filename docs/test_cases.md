# Test Cases — LedgerLens (Account Statement Analyzer)

_Generated from the automated pytest run on 2026-07-15. The **Actual output** column is captured live by test instrumentation (`record_case` fixture) — it reflects what the built system really returned, not what we hoped it would._

Suite status: **58/58 recorded checks passed** (full pytest suite runs in CI on every push).

| # | Feature under test | Input | Expected output | Actual output | Result |
|---|---|---|---|---|---|
| TC-API-01 | CSV ingestion end-to-end | clean_bank_a.csv (71 rows, running balance, 3 months) | all 71 rows extracted; balances reconcile to the cent | count=71 validation=verified | PASS (1/1) |
| TC-API-02 | Bonus detectors on planted patterns | statement with planted duplicate, reversal, dishonour, fees, salary, ATM cash | duplicate_charge, hidden_fees, failed_transaction, salary_consistency, loan_affordability all fire | alert_types=['duplicate_charge', 'failed_transaction', 'hidden_fees', 'loan_affordability', 'salary_consistency'] | PASS (1/1) |
| TC-API-03 | Ask-your-statement chatbot grounding | question: 'How much did I spend on Uber?' | answer contains the pandas-computed Uber total (121.24 AUD, sign aside) | You spent -121.24 AUD across 6 transaction(s). | PASS (1/1) |
| TC-API-04 | Privacy lifecycle | persist without opt-in; then delete-my-data | persist -> 403; delete -> session gone (404) | 403 then 404 as expected | PASS (1/1) |
| TC-API-05 | Messy CSV normalization (edge case) _(edge case)_ | semicolon CSV, DD/MM/YYYY, European decimals (5.200,00), 2 preamble rows, newest-first | same 71 transactions, chronological, amounts exact to the cent | count=71 salary_amounts=[520000, 524000] | PASS (1/1) |
| TC-API-06 | Encrypted PDF upload (edge case) _(edge case)_ | password-protected PDF: first without password, then with 'demo1234' | 422 password_required, then full successful analysis | second upload status=ready | PASS (1/1) |
| TC-API-07 | Corrupt file handling (edge case) _(edge case)_ | garbage bytes with a %PDF header | processing ends in a friendly error state, not a crash | status=error error=Something went wrong processing this statement. Please try again. | PASS (1/1) |
| TC-API-08 | Credit-card statement semantics | card CSV where positive = spend; payments negative; no balance column | statement_type=credit_card; no savings rate; validation not_verifiable (no red failure) | type=credit_card savings=None validation=not_verifiable | PASS (1/1) |
| TC-CAT-01 | Rule categorisation | 'NETFLIX.COM 866-579-7172' (out) | Subscriptions | Subscriptions | PASS (12/12) |
| TC-CAT-02 | Sign-consistency guard | money-out row classified as Income | coerced to Others | Others | PASS (1/1) |
| TC-CAT-03 | Categorisation accuracy (measured) | 200-row labelled fixture, rules tier only (no LLM) | >= 90% accuracy | 96.0% (192/200) | PASS (1/1) |
| TC-FLAG-01 | Duplicate charge detection (bonus) | same merchant + same 19.99 amount, 1 day apart | one duplicate_charge alert linking both rows | 1 alert(s), txn_ids=['5ce31595735c', '1b7ebd1361b4'] | PASS (1/1) |
| TC-FLAG-02 | Hidden fee identification (bonus) | account fee 5.00 + ATM fee 2.50 + overdraft 15.00 among groceries | hidden_fees alert totalling 22.50 with avoidable tags | You paid 22.50 AUD in bank fees across 3 charge(s). Largest: 15.00 AUD (OVERDRAFT FEE). 2 look avoidable (ATM/late/overdraft/foreign-exchange fees). | PASS (1/1) |
| TC-FLAG-03 | Failed/returned transaction flagging (bonus) | 89.99 debit followed 2 days later by equal credit, same merchant | reversal pair linked in one alert | 1 linked pair(s) | PASS (1/1) |
| TC-FLAG-04 | Salary consistency analysis (bonus) | monthly salary in all 3 statement months, 1-day payday drift | salary detected, present every month, no missing months | Salary of ~5,200.00 AUD (monthly) arrived in 3/3 month(s) — every month, on schedule. | PASS (1/1) |
| TC-FLAG-05 | Cash-heavy behaviour alert (bonus) | cash withdrawals = 40% of monthly spending, 3 months | cash_heavy alert with worst-month share 40% | 1,200.00 AUD withdrawn as cash. In Mar 2026, cash was 40% of your spending. Cash can't be itemised, so a growing share of your budget is untracked. | PASS (1/1) |
| TC-FLAG-06 | Loan affordability estimate (bonus) | median income 5200.00/m, existing EMI 1450.00/m, 40% DTI cap | max additional repayment 63000 cents/month | max_emi=63000 principal~7531920 | PASS (1/1) |
| TC-FLAG-07 | Personalised saving suggestions (bonus) | Netflix 15.99 monthly recurring | subscriptions lever = 1599 cents/month | levers=1599 | PASS (1/1) |
| TC-INS-01 | Monthly income/expenses/savings rate | 3 months: salary 5200/5200/5240, Netflix 15.99, groceries 400, transfer-out 800 monthly | March: income 520000c, expenses 41599c (transfer excluded), savings rate ~0.92 | income=520000 expenses=41599 rate=0.92 | PASS (1/1) |
| TC-INS-02 | Recurring payment detection | salary on 25th/26th/25th with amounts 5200/5200/5240; Netflix monthly 15.99 | both detected as monthly recurring despite day/amount jitter | salary=monthly netflix=monthly | PASS (1/1) |
| TC-INS-03 | Unusual spike detection | Dining: 20.00, 22.00, then 470.00 in May | May flagged as a Dining spike with driver transactions | spikes=[('2026-05', 45000)] | PASS (1/1) |
| TC-NORM-01 | Amount normalization | raw amount string '1,234.56' | 123456 cents | 123456 cents | PASS (15/15) |
| TC-NORM-02 | Date disambiguation (DD/MM vs MM/DD) | ambiguous dates 01/03/2026..28/03/2026 incl. day 13 and 28 | parsed day-first as March 2026, chronological | ['2026-03-01', '2026-03-05', '2026-03-12', '2026-03-13', '2026-03-28'] | PASS (1/1) |
| TC-PDF-01 | Password-protected PDF handling (edge case) _(edge case)_ | encrypted PDF uploaded without, then with, its password | PasswordRequired raised without password; decrypts in memory with it | decrypted OK, 2 page(s) | PASS (1/1) |
| TC-PDF-02 | Chunk merge / duplicate-safe overlap handling | two overlapping extraction chunks sharing page 2 (row 'B' appears in both) | overlap page dropped from the later chunk; a genuine same-amount duplicate is preserved | rows=['A', 'B', 'C'] | PASS (1/1) |
| TC-PDF-03 | Garbage input handling (edge case) _(edge case)_ | a file with a %PDF header followed by random bytes | clean failure (no crash/stack trace to the user; pipeline converts to a friendly error) | raised PdfStreamError | PASS (1/1) |
| TC-PII-01 | PII masking (account number) | description containing 11-digit account number 99887766123 | digits masked, last 4 kept | TRANSFER TO SAVINGS ACC ACCT-****6123 | PASS (1/1) |
| TC-PII-02 | PII masking (negative case) | Luhn-invalid 16-digit reference 4532...0367 | NOT reported as a card number (masked as generic account-like run) | cards=0 accounts=1 out=REF ACCT-****0367 | PASS (1/1) |
| TC-SUM-01 | NL summary numeric verifier | summary sentence containing 9999.42 — a number not present in computed facts | verifier rejects it | offending=['9999.42'] | PASS (1/1) |
| TC-SUM-02 | Natural-language summary generation | 3-month statement facts (income 15600.00, groceries 1830.00) | plain-English summary whose every number is verified against computed facts | verified=True text=You made 6 transactions between 2026-03-01 to 2026-05-31. You received 15600.0 in income and spent 1... | PASS (1/1) |
| TC-VAL-01 | Balance reconciliation | opening 1000.00, debit 50.00, credit 200.00, closing 1150.00 | status=verified, delta=0 | status=verified delta=0 | PASS (1/1) |
| TC-VAL-02 | Sign-flip self-heal | debit/credit columns swapped by extraction (net -150.00 instead of +150.00) | flip applied automatically; reconciliation passes | sign_flip_applied=True status=verified | PASS (1/1) |
| TC-VAL-03 | Per-row balance continuity | one corrupted running-balance row among three | exactly that row flagged with balance_mismatch | mismatches=['c537842f7766'] | PASS (1/1) |

Total documented cases: **33** (edge cases: 5). Each row maps to a named pytest test in `backend/tests/`; run `python -m pytest backend/tests -q` to reproduce.