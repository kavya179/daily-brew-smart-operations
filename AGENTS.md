# AGENTS.md – Brew Buddy – Daily Brew Smart Operations Platform

## 1. Project Overview & Objectives
**Brew Buddy – Daily Brew Smart Operations Platform** is a Django + SQLite web application built for an Associate Software Engineer take-home assignment. It unifies:
1. **Part B – Brew Buddy AI Customer Assistant (`assistant` app):** Customer-facing AI assistant powered by the Google Gemini REST API (`requests`), grounded in 16 JSON knowledge-base entries (`/kb`), focused keyword/Hinglish retrieval, strict medical/off-topic guardrails, live read-only SQLite order lookup, honest missing-key fallback, and a 15-question evaluation runner (`/eval`).
2. **Part C – Customer Support & Order Management Tool (`operations` app):** Staff operations dashboard with 1,000 seeded orders and 28 sample tickets, indexed order search (phone, Order ID, AWB), product catalog sales analytics, ticket creation and Open/Resolved toggling, deterministic editable reply drafts, and automated delay (`>7d`) / repeat-caller flags.

---

## 2. Technology Stack
- **Backend:** Python 3.13, Django 6.1 (`daily_brew`, `assistant`, `operations`)
- **Database:** SQLite (`db.sqlite3`) via Django ORM with explicit B-tree indexes
- **Frontend:** Django Templates (HTML5), Bootstrap 5.3 (CDN), custom coffeehouse CSS (`#30231D`, `#F5EFE6`, `#75866A`, `#C58B55`, `#FFFFFF`), Google Fonts (`Playfair Display` + `Inter`), Lucide Icons (CDN), Chart.js 4 (CDN), vanilla JavaScript
- **AI Integration:** Google Gemini REST API via `requests` (no heavy SDK abstractions)
- **Environment Management:** `python-dotenv` loading `.env` locally (`.env.example` committed)

---

## 3. Project Folder Structure
```text
daily-brew-smart-operations/
├── AGENTS.md                   # Project rules, architecture, and commands for AI/human devs
├── AI_NOTES.md                 # Genuine AI mistakes caught, human decisions, and reflection
├── README.md                   # Setup, usage, KB/Gemini docs, eval metrics, and limitations
├── REDESIGN_REPORT.md          # Summary of the coffeehouse UI/UX polish pass
├── .env.example                # Environment variable template (no real secrets)
├── .gitignore                  # Excludes .env, .venv, db.sqlite3, and Python cache files
├── manage.py                   # Django CLI entrypoint
├── requirements.txt            # Pinned Python dependencies
├── ai-logs/                    # Sanitized AI coding session transcripts & git log evidence
├── daily_brew/                 # Django settings, root URL routing, WSGI/ASGI
├── assistant/                  # Part B – Brew Buddy AI, KB explorer & Analytics/Evaluation UI
│   ├── baseline.py             # Full-KB baseline assistant (reference benchmark)
│   ├── improved.py             # Top 1–3 KB retrieval, safety, order lookup & threshold gate
│   ├── kb_loader.py            # /kb JSON loader, plural/Hinglish scoring & score pruning
│   ├── safety.py               # Medical, off-topic, greeting/thanks & angry-tone rules
│   ├── gemini_client.py        # Gemini REST client via requests + retry + token tracking
│   ├── models.py               # ChatMessage SQLite persistence
│   ├── views.py / urls.py      # chat, kb, eval_results, /api/chat/, /api/clear/
│   ├── tests.py                # Part B unit & integration tests
│   └── templates/assistant/    # chat.html, kb.html, eval_results.html
├── operations/                 # Part C – Dashboard, Orders, Products, Tickets, Settings
│   ├── models.py               # Indexed Order & Ticket SQLite models
│   ├── services.py             # Indexed order search, analytics, catalog stats, draft replies
│   ├── context_processors.py   # Live SQLite alert counts for the top navbar
│   ├── seed_data.py            # 1,000 realistic orders + 28 tickets generator
│   ├── management/commands/    # seed_operations_data management command
│   ├── views.py / urls.py      # dashboard, orders, products, tickets, create/toggle, settings
│   ├── tests.py                # Part C unit & integration tests
│   └── templates/operations/   # dashboard.html, orders.html, products.html, tickets.html, settings.html
├── kb/                         # 16 JSON knowledge-base entries
├── eval/                       # questions.txt, expected.md, run_eval.py, results.json/.csv
├── screenshots/                # Application screenshots
├── templates/
│   ├── base.html               # Coffeehouse SaaS shell, 8-link sidebar, topbar & accessibility skip-link
│   └── includes/pagination.html
└── static/
    ├── css/styles.css          # Coffeehouse theme, responsive rules & reduced-motion support
    └── js/main.js              # Lucide init, mobile sidebar drawer, confirmations & toast helper
```

---

## 4. Backend & Frontend Architecture
- **Backend Architecture:** Views stay thin and delegate business logic to service modules:
  - `assistant/improved.py` orchestrates: (1) greetings/thanks → (2) medical/off-topic guardrails → (3) read-only SQLite order lookup via `operations/services.py` → (4) follow-up context expansion + `kb_loader.retrieve_relevant_kb` → (5) confidence-threshold gate (`kb_no_match`) → (6) Gemini API (`gemini_client.py`) or deterministic fallback.
  - `assistant/baseline.py` formats all 16 KB entries into a single prompt for direct token/latency/quality comparison.
  - `operations/services.py` handles indexed order search, bulk ticket enrichment (avoiding N+1 SQL queries), deterministic draft reply templates, and real SQLite sales/catalog aggregations.
- **Frontend Architecture:** All pages extend `templates/base.html` and reuse `templates/includes/pagination.html`. Dynamic interactivity uses vanilla JS (`fetch` for `/assistant/api/chat/` and `/assistant/api/clear/`, clipboard copy for ticket drafts, Chart.js for dashboard analytics).

---

## 5. Important Files & Responsibilities
- `daily_brew/settings.py`: Loads `.env`, configures SQLite, `INSTALLED_APPS`, `STATICFILES_DIRS`, `nav_notifications` context processor, `GEMINI_API_KEY`, and `GEMINI_MODEL`.
- `assistant/kb_loader.py` & `/kb/*.json`: Knowledge-base loading, pluralization, Hinglish synonyms, and confidence pruning.
- `assistant/safety.py`: Deterministic medical disclaimers, off-topic redirection, greetings, and frustration detection.
- `assistant/gemini_client.py`: Direct `requests.post` integration with Gemini `generateContent` endpoint, 1-retry on `429`/`503`, and `usageMetadata` extraction.
- `operations/models.py`: `Order` and `Ticket` models with explicit B-tree indexes.
- `operations/services.py`: Order search, catalog aggregation, sales analytics, ticket enrichment, and deterministic reply drafts.
- `eval/run_eval.py`: Evaluates Baseline vs. Improved across 15 questions and writes `eval/results.json` and `eval/results.csv`.

---

## 6. Coding Conventions
1. **Beginner-friendly & modular:** Keep views concise and place reusable logic in `services.py` or `assistant/` modules.
2. **Zero fake metrics or hidden failures:** Label fallback token counts as `estimated`, non-AI responses as deterministic/fallback, and ticket replies as drafts (not sent automatically).
3. **Deterministic Part C:** Suggested ticket replies must remain deterministic Python templates (`build_suggested_reply`) with zero LLM API calls.
4. **Template inheritance:** Extend `templates/base.html` and avoid dead links or placeholder pages.

---

## 7. Database Information
- **Engine:** SQLite (`db.sqlite3`), configured in `daily_brew/settings.py`.
- **Models:**
  - `operations.Order`: Indexed on `order_id` (unique), `customer_phone`, `awb_number`, `status`, `created_at`, plus composite `(customer_phone, -created_at)`.
  - `operations.Ticket`: Indexed on `(status, -created_at)` and `(customer_phone, status)`, with optional FK to `Order`.
  - `assistant.ChatMessage`: Session-keyed chat history storing role, mode, source, `is_ai_generated`, `retrieved_kb_ids`, tokens, `token_source`, and `latency_ms`.

---

## 8. Gemini API Configuration
- Copy `.env.example` to `.env` and set:
  - `GEMINI_API_KEY=<your-google-ai-studio-key>`
  - `GEMINI_MODEL=gemini-2.5-flash` *(Note: `gemini-2.0-flash` returns HTTP 404 as retired on this API endpoint.)*
- When `GEMINI_API_KEY` is blank or invalid, Brew Buddy automatically uses deterministic fallback responses and sets `is_ai_generated=False` and `token_source='estimated'`.

---

## 9. Installation, Run & Test Commands (Windows PowerShell)
```powershell
# 1. Create and use local virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Configure environment variables
Copy-Item .env.example .env

# 3. Apply migrations and seed 1,000 orders + 28 tickets
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_operations_data

# 4. Verify configuration, migrations, and all 22 tests
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test

# 5. Run 15-question Part B evaluation
.\.venv\Scripts\python.exe eval/run_eval.py

# 6. Start the server (http://127.0.0.1:8000/)
.\.venv\Scripts\python.exe manage.py runserver
```

---

## 10. Instructions for AI Coding Tools & Protected Files
- **Do NOT modify or delete:**
  - `.env` or `db.sqlite3` user/seeded data (never run `seed_operations_data --reset` unless explicitly requested).
  - `assistant/baseline.py` full-KB behavior (must send all `/kb` entries to serve as the benchmark baseline).
  - Medical/off-topic safety rules in `assistant/safety.py`.
  - Deterministic reply logic in `operations/services.py`.
- **Security Rules:**
  - Never hardcode, print, log, or commit `GEMINI_API_KEY` or `SECRET_KEY`.
  - Verify `.env`, `.venv`, and `db.sqlite3` remain excluded in `.gitignore`.
  - Keep CSRF tokens (`{% csrf_token %}` / `X-CSRFToken`) on all state-changing forms/APIs and validate redirect URLs via `url_has_allowed_host_and_scheme`.
