# Daily Brew – Smart Operations Platform

## 1. Project Overview
**Daily Brew – Smart Operations Platform** is a Django and SQLite web application built for the Associate Software Engineer take-home assignment. It unifies two core operational tools into one coffee-themed SaaS dashboard:

1. **Part B – Brew Buddy AI Customer Assistant (`assistant`)**: A grounded customer assistant powered by the Google Gemini REST API (`requests`) with a 16-document JSON knowledge base (`/kb`), keyword-based retrieval, safety guardrails, deterministic local fallback mode, and an automated 15-question evaluation suite (`/eval`).
2. **Part C – Customer Support & Order Management Tool (`operations`)**: A staff triage dashboard backed by 1,000 seeded sample orders and 28 support tickets, featuring indexed order search, latest-order lookup per ticket, deterministic editable suggested replies, and automated delay/multi-ticket flags.

---

## 2. Features
- **Unified SaaS Dashboard (`/`)**: Live SQLite KPI cards (**Total Orders**, **Open Tickets**, **Shipped Orders**, **Delayed Orders**), quick navigation to Part B and Part C, a Recent Orders table, and an Open Tickets preview.
- **Brew Buddy AI (`/assistant/`)**:
  - Persistent per-session chat history in SQLite (`ChatMessage`), loading spinner, quick sample prompts, and error handling.
  - Mode switcher comparing **Improved** (top 2–3 KB docs + safety guardrails) vs **Baseline** (full 16-doc KB prompt).
  - Enforced safety rules & grounded order lookup: medical/pregnancy/heart/medication queries refer to a doctor; off-topic queries (e.g., IPL) are declined; greetings, follow-ups, Hinglish queries, and live SQLite order lookups (`DB-XXXX`, AWB, or 10-digit phone) are handled directly without inventing details.
  - Clear setup banner and honest *Local Fallback (Not AI-Generated)* mode when `GEMINI_API_KEY` is absent.
- **Evaluation Results (`/assistant/evaluation/`)**: Side-by-side display of `eval/results.json` comparing Baseline vs Improved token usage, latency, and deterministic rubric checks.
- **Order Management (`/orders/`)**: Indexed search by customer phone number (with `+91`/digit normalization), Order ID, or AWB tracking number; newest-first sorting; status and `Delayed (>7d)` filters; pagination (25/page); and empty/error states.
- **Support Tickets (`/tickets/`)**: Clean ticket queue table, collapsible **New Ticket** creation form (`POST /tickets/create/`), Open/Resolved filter and toggle, customer's latest order card, automated **`Shipped >7 days ago`** and **`Multiple Open Tickets`** flags, deterministic editable **draft** replies (`Packed`, `Shipped`, `Delivered`, `Returned`, `No order`) clearly distinguished from sent messages, and one-click clipboard copy.
- **Products (`/products/`), Knowledge Base (`/assistant/kb/`), & Settings (`/settings/`)**: Searchable 8-item product catalog with live SQLite order/revenue totals, 16-entry KB explorer, and live workspace configuration summary.

---

## 3. Technology Stack
- **Backend:** Python 3.13, Django 6.1
- **Database:** SQLite (`db.sqlite3`) via Django ORM
- **Frontend:** Django Templates, HTML5, CSS3 (`static/css/styles.css`), Bootstrap 5.3 (CDN), Lucide Icons (CDN), Chart.js 4 (CDN), Google Fonts (`Playfair Display` & `Inter`), vanilla JavaScript
- **AI Integration:** Google Gemini REST API via `requests` (no heavy SDK abstractions)
- **Configuration:** `python-dotenv` loading `.env`

---

## 4. Prerequisites & 5-Minute Setup (Windows PowerShell)

### Prerequisites
- Python 3.10+ (tested on Python 3.13.7) and `pip`
- Git
- *(Optional)* A Google AI Studio `GEMINI_API_KEY` (the app works locally in deterministic fallback mode without a key)

### Quick Installation & Run Commands (< 5 Minutes)

> **Important:** Apply migrations before opening `http://127.0.0.1:8000/`. If migrations are skipped, Django can start successfully but the dashboard will fail with `no such table: operations_order`.

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create .env from .env.example (see Environment Variable Setup below)
Copy-Item .env.example .env

# 4. Apply SQLite database migrations
python manage.py migrate

# 5. Seed 1,000 realistic sample orders and 28 sample support tickets
python manage.py seed_operations_data

# 6. Verify configuration and run all 22 automated tests
python manage.py check
python manage.py test

# 7. Run the 15-question Part B evaluation (optional; saves eval/results.json & .csv)
python eval/run_eval.py

# 8. Start the development server
python manage.py runserver
```

*(If PowerShell blocks `Activate.ps1`, invoke `.\.venv\Scripts\python.exe` directly instead of `python`.)*

Open `http://127.0.0.1:8000/` in your browser.

---

## 5. Environment Variable Setup
Copy `.env.example` to `.env` (never commit `.env` to Git):

```env
SECRET_KEY=change-me-to-a-secure-random-django-secret-key
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash

# Optional Evaluation Cost Calculation (USD per 1M tokens)
EVAL_INPUT_PRICE_PER_1M=
EVAL_OUTPUT_PRICE_PER_1M=
```

- When `GEMINI_API_KEY` is blank, Brew Buddy automatically switches to **deterministic local fallback mode** and labels every fallback response as *Not AI-Generated* and token counts as `estimated`.
- Set `GEMINI_API_KEY` to a valid Google AI Studio key and restart `runserver` to enable live Gemini API responses and actual `usageMetadata` token counts.

---

## 6. Database, Sample Data Generation & Scaling to 100,000+ Orders

### Sample Data Generation
Run `python manage.py seed_operations_data` (or pass `--reset` to regenerate) to populate SQLite with:
- **1,000 realistic orders** (`DB-10001`–`DB-11000`) across ~450 customer phone numbers (creating repeat customers), spanning `Packed`, `Shipped` (including ~45 shipments >7 days old), `Delivered`, and `Returned`.
- **28 sample support tickets** (`TKT-5001`–`TKT-5028`) covering all order statuses, no-order cases, delayed shipments, and customers with multiple open tickets.

### How Search Scales to 100,000+ Orders & Why Database Indexes Help
- **B-Tree Indexes ($O(N) \rightarrow O(\log N)$):** `operations/models.py` defines explicit indexes on `order_id`, `awb_number`, `status`, `created_at`, and the composite index `(customer_phone, -created_at)`. At 100,000 orders, indexed lookups take ~17 B-tree comparisons instead of scanning 100,000 rows, and `(customer_phone, -created_at)` returns a customer's orders already sorted newest first.
- **Index-Friendly Queries:** `operations/services.py` normalizes phone variants (`9876543210`, `+919876543210`, `919876543210`) for `customer_phone__in` and uses `iexact`/`istartswith` on `order_id` and `awb_number` rather than leading-wildcard `LIKE '%term%'` (which defeats B-tree indexes).
- **No N+1 Queries:** `enrich_tickets_with_context()` paginates first (10 tickets/page) and runs two bulk queries (`GROUP BY` open-ticket counts and `customer_phone__in` for latest orders).
- **Beyond 100k Orders:** Switch deep pages to keyset pagination (`WHERE created_at < last_seen`), move from SQLite to PostgreSQL for concurrent staff writes and trigram indexes if needed, and archive old fulfilled orders.

---

## 7. Knowledge Base, Gemini API Integration & Baseline vs. Improved

### Knowledge Base (`/kb`)
The `/kb` directory contains **16 individual JSON documents** covering cold brew & bean storage, brewing recipes, caffeine levels, shipping timelines, product catalog/pricing, offers, returns/replacements, allergens, cancellations, B2B pantry, medical disclaimers, and support channels. `assistant/kb_loader.py` tokenizes queries, normalizes simple English plurals, expands common Hinglish terms, and ranks entries using keyword, title, category, and content weights.

### Gemini API Integration (`assistant/gemini_client.py`)
Brew Buddy integrates with the Google Gemini REST API (`generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`) via Python `requests`, reading `GEMINI_API_KEY` and `GEMINI_MODEL` (`gemini-2.5-flash`) from `.env` via `python-dotenv`. It includes a single retry on transient HTTP `429`/`503` spikes, extracts actual `usageMetadata` token counts when available, and switches cleanly to a clearly labeled deterministic fallback when no API key is configured.

### Baseline vs. Improved Approach

| Aspect | Baseline (`assistant/baseline.py`) | Improved (`assistant/improved.py`) |
| --- | --- | --- |
| **KB Context Sent** | Entire `/kb` folder (all 16 JSON docs) on every request | Top 1–3 relevant `/kb` docs selected via keyword + Hinglish synonym scoring and relative-score pruning (`kb_loader.py`) |
| **Safety Guardrails** | Relies solely on general prompt instructions | Deterministic pre-check (`safety.py`) blocks medical advice (pregnancy/heart/meds), declines off-topic queries (e.g., IPL), handles greetings, and flags angry tone |
| **Order Assistance** | No live database lookup | Read-only SQLite lookup via `operations/services.py` when an Order ID (`DB-XXXX`), AWB, or 10-digit phone is provided |
| **Out-of-KB Handling** | May extrapolate or send unnecessary context | Confidence threshold (`kb_no_match`) refuses unsupported queries before calling Gemini and asks helpful clarification questions |
| **Prompt Size** | Large fixed context (~1,645 actual input tokens/query) | Compact context (~321 avg input tokens/query, ~80.5% input reduction) |

---

## 8. Actual Evaluation Results (`eval/run_eval.py`)
The table below reports the **actual observed output** saved in `eval/results.json` and `eval/results.csv` from running `python eval/run_eval.py` across the 15 questions in `eval/questions.txt` using the live Google Gemini API (`GEMINI_MODEL=gemini-2.5-flash`).

| Metric | Baseline (Full 16-Doc KB) | Improved (Top 1–3 KB + Threshold + Safety) |
| --- | --- | --- |
| Questions Evaluated | 15 | 15 |
| Avg Input Tokens | 1,645.27 *(15/15 actual)* | 320.87 *(10/15 actual, 5/15 deterministic estimated)* |
| Avg Output Tokens | 79.47 *(15/15 actual)* | 131.07 *(10/15 actual, 5/15 deterministic estimated)* |
| Avg Latency | 5,610.63 ms | 4,420.59 ms |
| Actual Gemini Token Runs | 15 / 15 | 10 / 15 *(4 safety rules + 1 out-of-KB threshold gate)* |
| Deterministic Rubric Checks Passed | 14 / 15 | 15 / 15 |
| Est. Cost / 1,000 Questions (USD) | Not calculated *(prices not configured)* | Not calculated *(prices not configured)* |

> **Calculating Cost with Custom Model Prices:** Pass `--input-price-per-1m` and `--output-price-per-1m` (USD per 1M tokens) to calculate estimated cost per 1,000 queries:
> ```powershell
> python eval/run_eval.py --input-price-per-1m <INPUT_USD> --output-price-per-1m <OUTPUT_USD>
> ```

---

## 9. Token, Cost & Budget Audit Methodology
- **Actual Tokens:** When the Gemini API responds, `assistant/gemini_client.py` reads `usageMetadata.promptTokenCount` and `usageMetadata.candidatesTokenCount` directly and marks `token_source = "actual"`.
- **Estimated Tokens (Fallback Only):** When `GEMINI_API_KEY` is not configured or API metadata is unavailable, `estimate_tokens()` uses a transparent `round(len(text) / 4)` heuristic and marks `token_source = "estimated"`.
- **Cost per 1,000 Questions:** Never hardcoded or guessed. `eval/run_eval.py` requires user-supplied `--input-price-per-1m` and `--output-price-per-1m` (or `EVAL_INPUT_PRICE_PER_1M` / `EVAL_OUTPUT_PRICE_PER_1M`):
  $$\text{Cost per 1,000} = \left(\frac{\text{Avg Input Tokens}}{1{,}000{,}000} \times P_{\text{in}} + \frac{\text{Avg Output Tokens}}{1{,}000{,}000} \times P_{\text{out}}\right) \times 1{,}000$$
- **₹200 Assignment Budget Audit:** Latest `eval/results.json` recorded `24,679` Baseline + `4,703` Improved actual input tokens and `1,192` Baseline + `1,323` Improved actual output tokens (`25` live Gemini calls), plus `1` logged SQLite `ChatMessage` (`555` in / `135` out). Because local code has no access to Google AI Studio/Cloud billing invoices (Free Tier vs. Pay-As-You-Go), actual billed INR spend is **not verifiable from local logs alone** and requires checking the developer's Google AI Studio billing dashboard.

---

## 10. Screenshots
Application screenshots are stored in `screenshots/`:
- `screenshots/01-overview-dashboard.png` – Redesigned Dashboard (`/`) showing hero banner, KPI cards, and 14-day sales/orders charts.
- `screenshots/02-brew-buddy-chat.png` – Redesigned Ask Brew Buddy (`/assistant/`) showing live Gemini response and KB doc badges.
- `screenshots/03-orders-search.png` – Order Management (`/orders/`) showing `Shipped >7d ago` delayed filter *(captured on earlier theme)*.
- `screenshots/04-support-tickets.png` – Support Tickets (`/tickets/`) showing latest order lookup, flags, and editable reply draft *(captured on earlier theme)*.
- `screenshots/05-evaluation-results.png` – Analytics / Evaluation Results (`/assistant/evaluation/`) showing Baseline vs Improved comparison *(captured on earlier theme)*.

---

## 11. Known Limitations
- **No Email/SMS Sending Integration:** Support ticket suggested replies are deterministic **drafts** copied via clipboard for manual sending; the platform does not automatically dispatch emails or SMS messages.
- **No Staff Login Gate on Operations Views:** `/admin/` requires authentication, while `/`, `/orders/`, `/products/`, `/tickets/`, `/settings/`, and `/assistant/evaluation/` do not yet enforce `@login_required` to keep demo evaluation frictionless.
- **Keyword Retrieval vs. Semantic Embeddings:** `assistant/kb_loader.py` uses fast zero-dependency keyword, singularization, and Hinglish synonym scoring rather than vector embeddings; phrasing far outside the synonym list may score lower.
- **Single-Node SQLite:** Suitable for local/demo concurrency; high-concurrency multi-agent production traffic requires PostgreSQL.

---

## 12. What I Would Improve With Another Week of Development
- Add staff authentication, `@login_required`, and role-based permissions across all `operations` and `analytics` views.
- Integrate a real transactional email provider (e.g., SMTP / SendGrid) with explicit "Send Reply" confirmation and delivery audit logs on `Ticket`.
- Add hybrid retrieval (BM25 + embeddings) and automated CI evaluation runs when API keys are supplied via secrets.
- Add CSV export for delayed shipments and refresh all screenshots (`03`–`05`) automatically via Playwright in CI.
