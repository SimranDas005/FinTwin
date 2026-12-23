# FinTwin AI Service Benchmark Report

Generated: 2026-12-23T23:25:22Z  
Service mode: `local-tool-calling` (Python standard-library HTTP server, deterministic tools, no LLM calls)  
Dataset: [bank_statement_nov_2026.csv](../data/bank_statement_nov_2026.csv) — 30 transactions  
Known-answer questions: [questions.json](questions.json) — 95 questions  
Latency sampling: 3 measured passes over all questions (5 warm-up requests excluded)  

## Results

- **Known-answer accuracy:** **95/95 (100.00%)** — handled=true and every required known-answer fact present.
- **Fact checks matched:** 407/407 (100.00%)
- **Latency (end-to-end local HTTP, mean / median / p95 / p99):** 0.501 ms / 0.49 ms / 0.608 ms / 0.728 ms
- **Server processing latency (mean / median / p95 / p99):** 0.299 ms / 0.293 ms / 0.362 ms / 0.483 ms
- **Measured cost:** **$0.000000 total**, $0.00000000 per question (0 paid external API calls, 0 model tokens)
- **Error / fallback count:** 0 failures, handled=false count 0

### How cost was measured

The service runs entirely on deterministic Python tools over the supplied transaction list. It makes no external LLM or embedding calls, so its measured billed cost is $0.000000 and token usage is zero. (`/ask` returns `usage.cost_usd = 0.0` for every request, including `cost_basis`.) A hosted-LLM mode was not configured or benchmarked; its token pricing would need to be measured separately.

### Accuracy by category

| Category | Correct | Total | Accuracy |
|---|---:|---:|---:|
| summary | 13 | 13 | 100.0% |
| categories | 19 | 19 | 100.0% |
| merchant_lookup | 27 | 27 | 100.0% |
| subscriptions | 14 | 14 | 100.0% |
| date_filter | 8 | 8 | 100.0% |
| amount_filter | 5 | 5 | 100.0% |
| top_transactions | 3 | 3 | 100.0% |
| full_analysis | 6 | 6 | 100.0% |

### Latency detail

| Measurement | Min | Mean | Median | P95 | P99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| Client end-to-end HTTP (ms) | 0.43 | 0.501 | 0.49 | 0.608 | 0.728 | 0.74 |
| Server processing (ms) | 0.242 | 0.299 | 0.293 | 0.362 | 0.483 | 0.507 |

Latency was measured on the local machine over loopback HTTP (new connection per request, JSON encode/decode and server work included, client-side wall clock). Server latency is the service's own measured processing time. Cloud network latency and cold starts are not included.

### Scope and limitations

- This is a deterministic, auditable tool-calling evaluation on one 30-transaction sample statement; the 95 questions cover the supported intents and were independently computed from the raw CSV by `build_questions.py`.
- A question is marked correct only when the service reports `handled=true` and every required fact for that question is present in the answer. Free-form questions outside the supported intents return `handled=false` so FinTwin can fall back to its existing LLM/fallback path.
- The measured cost is $0 because this mode makes no paid LLM or embedding calls. An optional hosted-LLM mode, if added later, would have separate token-based cost and different latency/accuracy characteristics not captured here.
- Results reflect HTTP loopback latency on the benchmark machine; deployed cloud latency includes additional network, cold-start, and platform overhead.

### Per-question results (accuracy pass)

| ID | Category | Question | Result | Client latency (ms) | Tools called |
|---|---|---|---|---:|---|
| Q001 | summary | What is my total income? | PASS | 0.493 | get_summary |
| Q002 | summary | What are my total expenses? | PASS | 0.510 | get_summary |
| Q003 | summary | What are my net savings? | PASS | 0.477 | get_summary |
| Q004 | summary | What is my savings ratio? | PASS | 0.490 | get_summary |
| Q005 | summary | How many transactions do I have? | PASS | 0.529 | get_summary |
| Q006 | summary | How many income transactions do I have? | PASS | 0.500 | get_summary |
| Q007 | summary | How many expense transactions do I have? | PASS | 0.525 | get_summary |
| Q008 | summary | What is my average expense? | PASS | 0.507 | get_summary |
| Q009 | summary | What is my average income? | PASS | 0.488 | get_summary |
| Q010 | summary | What was my largest expense? | PASS | 0.483 | get_summary |
| Q011 | summary | What was my largest income? | PASS | 0.480 | get_summary |
| Q012 | summary | What are my total income and total expenses? | PASS | 0.476 | get_summary |
| Q013 | summary | How much did I spend in total? | PASS | 0.506 | get_summary |
| Q014 | categories | How much did I spend on groceries? | PASS | 0.485 | spending_by_category |
| Q015 | categories | How much did I spend on Food & Dining? | PASS | 0.478 | spending_by_category |
| Q016 | categories | How much did I spend on shopping? | PASS | 0.476 | spending_by_category |
| Q017 | categories | How much did I spend on transport? | PASS | 0.477 | spending_by_category |
| Q018 | categories | How much did I spend on rent? | PASS | 0.468 | spending_by_category |
| Q019 | categories | How much did I spend on utilities? | PASS | 0.475 | spending_by_category |
| Q020 | categories | How much did I spend on healthcare? | PASS | 0.517 | spending_by_category |
| Q021 | categories | How much did I spend on entertainment? | PASS | 0.477 | spending_by_category |
| Q022 | categories | How much did I spend on education? | PASS | 0.489 | spending_by_category |
| Q023 | categories | How much did I spend on fitness? | PASS | 0.482 | spending_by_category |
| Q024 | categories | What percentage of my expenses are subscriptions? | PASS | 0.512 | get_subscriptions |
| Q025 | categories | What is my highest spending category? | PASS | 0.609 | get_highest_spending_category |
| Q026 | categories | Give me my category-wise spending breakdown. | PASS | 0.606 | category_breakdown |
| Q027 | categories | What percentage of my total expenses was rent? | PASS | 0.553 | spending_by_category |
| Q028 | categories | What share of total expenses was food & dining? | PASS | 0.528 | spending_by_category |
| Q029 | categories | Which category did I spend the most on, and how much? | PASS | 0.546 | get_highest_spending_category |
| Q030 | categories | How many grocery transactions did I have? | PASS | 0.519 | spending_by_category |
| Q031 | categories | How many food and dining transactions did I have? | PASS | 0.555 | spending_by_category |
| Q032 | categories | How many transactions were for rent? | PASS | 0.518 | spending_by_category |
| Q033 | merchant_lookup | How much did I spend at BigBasket? | PASS | 0.689 | filter_transactions |
| Q034 | merchant_lookup | How much did I spend at D-Mart? | PASS | 0.505 | filter_transactions |
| Q035 | merchant_lookup | How much did I spend at the grocery store? | PASS | 0.463 | filter_transactions |
| Q036 | merchant_lookup | How much was the Uber ride? | PASS | 0.522 | filter_transactions |
| Q037 | merchant_lookup | How much was the cab ride? | PASS | 0.504 | filter_transactions |
| Q038 | merchant_lookup | How much did I spend on the metro recharge? | PASS | 0.526 | filter_transactions |
| Q039 | merchant_lookup | How much did I spend on fuel? | PASS | 0.531 | filter_transactions |
| Q040 | merchant_lookup | How much was the Cafe Coffee Day order? | PASS | 0.495 | filter_transactions |
| Q041 | merchant_lookup | How much was the electricity bill? | PASS | 0.480 | filter_transactions |
| Q042 | merchant_lookup | How much was the mobile phone bill? | PASS | 0.488 | filter_transactions |
| Q043 | merchant_lookup | How much was the water bill? | PASS | 0.492 | filter_transactions |
| Q044 | merchant_lookup | How much was the Amazon order? | PASS | 0.482 | filter_transactions |
| Q045 | merchant_lookup | How much did I spend on Swiggy? | PASS | 0.507 | filter_transactions |
| Q046 | merchant_lookup | How much was the restaurant dinner? | PASS | 0.495 | filter_transactions |
| Q047 | merchant_lookup | How much was the Zomato order? | PASS | 0.474 | filter_transactions |
| Q048 | merchant_lookup | How much was the food delivery? | PASS | 0.515 | filter_transactions |
| Q049 | merchant_lookup | How much did I spend at the pharmacy? | PASS | 0.494 | filter_transactions |
| Q050 | merchant_lookup | How much was the gym membership? | PASS | 0.457 | filter_transactions |
| Q051 | merchant_lookup | How much were the movie tickets? | PASS | 0.458 | filter_transactions |
| Q052 | merchant_lookup | How much was the weekend outing? | PASS | 0.457 | filter_transactions |
| Q053 | merchant_lookup | How much was the book purchase? | PASS | 0.460 | filter_transactions |
| Q054 | merchant_lookup | How much was the online course? | PASS | 0.474 | filter_transactions |
| Q055 | merchant_lookup | How much was the clothing store purchase? | PASS | 0.451 | filter_transactions |
| Q056 | merchant_lookup | How much did I earn from salary? | PASS | 0.477 | filter_transactions |
| Q057 | merchant_lookup | How much did I earn from freelance? | PASS | 0.469 | filter_transactions |
| Q058 | merchant_lookup | How much did I receive from the UPI transfer? | PASS | 0.480 | filter_transactions |
| Q059 | merchant_lookup | How many transactions did I have at the pharmacy? | PASS | 0.501 | filter_transactions |
| Q060 | subscriptions | How much is Netflix? | PASS | 0.484 | get_subscription |
| Q061 | subscriptions | How much is YouTube Premium? | PASS | 0.467 | get_subscription |
| Q062 | date_filter | How much did I spend between 2026-11-01 and 2026-11-10? | PASS | 0.531 | filter_transactions |
| Q063 | date_filter | How much did I spend between 2026-11-15 and 2026-11-20? | PASS | 0.644 | filter_transactions |
| Q064 | date_filter | How much did I spend between 2026-11-26 and 2026-11-30? | PASS | 0.550 | filter_transactions |
| Q065 | date_filter | How much did I spend on 2026-11-14? | PASS | 0.509 | filter_transactions |
| Q066 | date_filter | How much did I earn on 2026-11-01? | PASS | 0.509 | filter_transactions |
| Q067 | amount_filter | How many transactions were over ₹2000? | PASS | 0.522 | filter_transactions |
| Q068 | amount_filter | How many transactions were under ₹300? | PASS | 0.515 | filter_transactions |
| Q069 | amount_filter | How many transactions were over ₹1000? | PASS | 0.524 | filter_transactions |
| Q070 | amount_filter | Which transactions were over ₹2000? | PASS | 0.513 | filter_transactions |
| Q071 | top_transactions | What are my top 5 expenses? | PASS | 0.500 | get_top_transactions |
| Q072 | top_transactions | What are my top 3 expenses? | PASS | 0.498 | get_top_transactions |
| Q073 | top_transactions | What are the top 3 income transactions? | PASS | 0.507 | get_top_transactions |
| Q074 | date_filter | How many transactions did I have on 2026-11-01? | PASS | 0.513 | filter_transactions |
| Q075 | amount_filter | List all transactions over ₹2000 | PASS | 0.506 | filter_transactions |
| Q076 | date_filter | What was my largest expense on 2026-11-30? | PASS | 0.489 | filter_transactions |
| Q077 | date_filter | How many transactions were there between 2026-11-01 and 2026-11-10? | PASS | 0.535 | filter_transactions |
| Q078 | subscriptions | What is my total subscription spending? | PASS | 0.487 | get_subscriptions |
| Q079 | subscriptions | What is my confirmed subscription waste? | PASS | 0.480 | get_subscriptions |
| Q080 | subscriptions | How many subscriptions do I have? | PASS | 0.480 | get_subscriptions |
| Q081 | subscriptions | Which subscriptions do I have and what do they cost? | PASS | 0.500 | get_subscriptions |
| Q082 | subscriptions | Should I cancel Netflix? | PASS | 0.462 | get_subscription |
| Q083 | subscriptions | Should I cancel YouTube Premium? | PASS | 0.495 | get_subscription |
| Q084 | subscriptions | Are my subscriptions counted as waste? | PASS | 0.489 | get_subscriptions |
| Q085 | subscriptions | How much could I save by cancelling Netflix? | PASS | 0.492 | get_subscription |
| Q086 | subscriptions | List my recurring payments. | PASS | 0.479 | get_subscriptions |
| Q087 | subscriptions | What is my subscription share of total expenses? | PASS | 0.500 | get_subscriptions |
| Q088 | subscriptions | How many active subscriptions do I have and what is the total subscription spending? | PASS | 0.558 | get_subscriptions |
| Q089 | subscriptions | Should I cancel my subscriptions? | PASS | 0.515 | get_subscriptions |
| Q090 | full_analysis | Give me a full financial analysis with total income, total expenses, net savings, savings ratio, highest category, subscription breakdown, and 3 saving recommendations. | PASS | 0.733 | get_summary, get_highest_spending_category, category_breakdown, get_subscriptions |
| Q091 | full_analysis | What are my total income, total expenses, net savings, and savings ratio? | PASS | 0.638 | get_summary, get_highest_spending_category, category_breakdown, get_subscriptions |
| Q092 | full_analysis | What is my highest spending category and its percentage of total expenses? | PASS | 0.543 | get_highest_spending_category |
| Q093 | full_analysis | Give me 3 practical saving recommendations based on my spending. | PASS | 0.619 | get_summary, get_highest_spending_category, category_breakdown, get_subscriptions |
| Q094 | full_analysis | Analyze my spending and tell me my total income, expenses, savings ratio, highest category, subscriptions, and whether I should cancel Netflix, with 3 saving tips. | PASS | 0.728 | get_summary, get_highest_spending_category, category_breakdown, get_subscriptions, get_subscription |
| Q095 | full_analysis | Where did my money go? | PASS | 0.585 | get_summary, get_highest_spending_category, category_breakdown, get_subscriptions |

## Reproduce

```bash
cd fintwin-ai-service
python3 benchmark/run_benchmark.py
python3 -m unittest discover -s tests -v
```

