# AGENTS.md – Daily Brew – Smart Operations Platform

## Project Overview
**Daily Brew – Smart Operations Platform** is an Associate Software Engineer take-home assignment built for clean architecture, beginner-friendly maintainability, and reliable delivery within an 8–10 hour window.

### Modules
1. **Part B – Brew Buddy AI Customer Assistant (`assistant` app)** *(Mandatory)*:
   - Customer-facing AI assistant powered by the Google Gemini REST API via Python `requests`.
   - Grounded in 16 `/kb/*.json` store knowledge entries with keyword retrieval (`improved.py`), full-KB reference (`baseline.py`), medical/off-topic safety guardrails (`safety.py`), deterministic fallback mode, and a 15-question evaluation runner (`/eval/run_eval.py`).
2. **Part C – Customer Support & Order Management Tool (`operations` app)**:
   - Staff operations dashboard backed by indexed `Order` and `Ticket` SQLite models, 1,000-order seeder, newest-first order search (phone, Order ID, AWB), latest-order lookup per open ticket, deterministic editable suggested replies, and delay/multi-ticket flags.

---

## Project Architecture
```text
daily-brew-smart-operations/
├── AGENTS.md
├── AI_NOTES.md
├── README.md
├── .env.example
├── .gitignore
├── manage.py
├── requirements.txt
├── daily_brew/                 # Django settings & root URL routing
├── assistant/                  # Part B – Brew Buddy AI & evaluation display
│   ├── baseline.py             # Full-KB baseline assistant
│   ├── improved.py             # Top 2–3 KB retrieval + safety guardrails
│   ├── kb_loader.py            # /kb loader & keyword/Hinglish scoring
│   ├── safety.py               # Medical, off-topic, and angry-tone checks
│   ├── gemini_client.py        # Gemini REST client via requests + token tracking
│   ├── models.py               # ChatMessage session persistence
│   ├── views.py / urls.py
│   ├── tests.py
│   └── templates/assistant/    # chat.html, eval_results.html
├── operations/                 # Part C – Customer Support & Order Management
│   ├── models.py               # Indexed Order & Ticket models
│   ├── services.py             # Order search, bulk ticket enrichment, deterministic replies
│   ├── seed_data.py            # 1,000 realistic orders + 28 tickets generator
│   ├── management/commands/    # seed_operations_data management command
│   ├── views.py / urls.py
│   ├── tests.py
│   └── templates/operations/   # dashboard.html, orders.html, tickets.html
├── kb/                         # 16 JSON knowledge base entries
├── eval/                       # questions.txt, expected.md, run_eval.py, results.json/.csv
├── screenshots/                # Directory for submission screenshots
├── templates/
│   ├── base.html               # Shared SaaS layout & 5-item responsive sidebar
│   └── includes/pagination.html
└── static/
    ├── css/styles.css          # Coffee-inspired theme (cream, espresso, caramel)
    └── js/main.js              # Mobile sidebar drawer toggle
```

---

## Technology Constraints
- **Backend:** Python, Django (`daily_brew`, `assistant`, `operations`)
- **Database:** SQLite (`db.sqlite3`) using Django ORM with explicit B-tree indexes
- **Frontend:** Django Templates (HTML), Bootstrap 5 (CDN), Bootstrap Icons (CDN), custom CSS, vanilla JavaScript
- **AI Integration:** Google Gemini REST API via `requests` (no heavy SDK abstractions)
- **Deterministic Part C:** Suggested replies in `operations/services.py` must remain deterministic Python templates (zero LLM API calls)
- **Secrets:** Environment variables loaded via `python-dotenv` (`.env` locally, `.env.example` committed)

---

## Coding Conventions
1. **Keep code simple and explainable:** Small, single-purpose views, models, and helpers with concise docstrings and comments on non-obvious logic.
2. **Separate business logic from views:** Place AI calls/retrieval in `assistant/` modules and order/ticket queries/replies in `operations/services.py`.
3. **Never hardcode secrets or fake metrics:** Read `SECRET_KEY` and `GEMINI_API_KEY` from environment variables; label fallback tokens as `estimated` and non-AI replies honestly.
4. **UI & Template inheritance:** Extend `templates/base.html`, reuse partials like `templates/includes/pagination.html`, and avoid dead links or placeholder pages.

---

## Commands (Windows PowerShell)
```powershell
# Install dependencies
pip install -r requirements.txt

# Configure environment variables
Copy-Item .env.example .env

# Run database migrations and seed Part C data (1,000 orders + 28 tickets)
python manage.py migrate
python manage.py seed_operations_data

# Verify configuration and run all tests
python manage.py check
python manage.py test

# Run Part B evaluation (saves eval/results.json and eval/results.csv)
python eval/run_eval.py

# Start the development server
python manage.py runserver
```
