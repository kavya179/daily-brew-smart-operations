# AI_NOTES.md – Engineering Review, Mistakes & Reflection

This document records genuine AI-assisted development issues discovered during implementation, evaluation, and QA of **Brew Buddy – Daily Brew Smart Operations Platform**, along with developer decisions and workflow reflections. No incidents or conversations have been fabricated.

---

## A. Three AI Mistakes or Suboptimal Suggestions

### 1. KB Keyword Double-Counting & Missing Singularization Caused Product/Storage Misranking
- **What the AI suggested or implemented:**
  `assistant/kb_loader.py` matched keywords via raw substring checks (`kw in query_lower`), lacked singular/plural normalization, and `kb/03_cold_brew_recipe.json` included generic `"brew"` alongside `"cold brew"`, while `kb/07_product_catalog_cold_brew.json` omitted `"cold brew"`.
- **Why it was incorrect or suboptimal:**
  Every question containing `"cold brew"` gave `03_cold_brew_recipe` double points (`"cold brew"` + `"brew"`). Meanwhile, plural terms like `"bottles"` and `"prices"` failed to match singular keywords (`"bottle"`, `"price"`), causing `"What cold brew bottles do you sell and what are the prices?"` to prune `07_product_catalog_cold_brew` and Gemini to reply *"knowledge base does not have information"*. The same issue initially caused Q8 (angry leaking bottle) to miss `12_returns_refunds_damaged_items`.
- **How the issue was discovered:**
  Detected via `python eval/run_eval.py` (which initially flagged Q8 as `needs_review`) and via live 9-scenario chatbot verification (`1_Product` failing to retrieve product pricing).
- **How it was tested:**
  Inspected raw `score_entry()` scores per document via Python CLI, added regression test `test_keyword_retrieval_limits_to_top_3` checking `product_results[0]['id'] == '07_product_catalog_cold_brew'` in `assistant/tests.py`, and re-ran live `run_improved()` and `eval/run_eval.py`.
- **What correction was made:**
  Added simple singularization (`token[:-1]`) in `tokenize()`, switched single-word keyword checks to whole-word/token matching, removed duplicate `"brew"` from `03_cold_brew_recipe.json`, added `"cold brew"`, `"sell"`, `"pricing"`, and `"flavors"` to `07_product_catalog_cold_brew.json`, and pruned weak trailing matches (`score >= max(min_score, top_score * 0.55)`).
- **What was learned:**
  Heuristic keyword RAG must be tested against realistic phrasing variants (plurals, Hinglish, overlapping brand phrases like `"cold brew"`), not only clean canonical queries.

---

### 2. Medical Safety Regex Gaps, Weak Out-of-KB Threshold, and Open Redirect in Ticket Toggle
- **What the AI suggested or implemented:**
  1. `assistant/safety.py` used exact regex word-boundaries for singular terms (`\bmedication\b`, `'heart condition'`).
  2. `retrieve_relevant_kb()` used `min_score = 2.0`, and `improved.py` had no strict gate skipping Gemini when no KB doc matched.
  3. `operations/views.py` validated `next_url` redirects using `if next_url and next_url.startswith('/'):`.
- **Why it was incorrect or suboptimal:**
  1. Queries like `"Can I drink cold brew with my medications?"` or `"I am a heart patient"` bypassed the deterministic medical guardrail.
  2. `"Do you sell tea bags or matcha powder?"` falsely matched `02_beans_storage` via the weak single keyword `"powder"` (`3.5` points).
  3. `next_url.startswith('/')` permits protocol-relative open redirects such as `//evil.com/phish`.
- **How the issue was discovered:**
  Discovered during a security & QA code audit by inspecting `safety.py`, `kb_loader.py`, and `operations/views.py`, then reproducing each case with targeted unit tests.
- **How it was tested:**
  Added unit tests in `assistant/tests.py` (`test_medical_safety_rule_triggers_for_pregnancy_and_heart`, `test_unsupported_out_of_kb_question_is_handled_honestly`, `test_confidence_threshold_skips_gemini_for_unsupported_queries`) and `operations/tests.py` (`test_resolved_ticket_does_not_trigger_multiple_open_flag_and_blocks_open_redirect`).
- **What correction was made:**
  Added plural/cardiac variants (`medications`, `medicines`, `tablets`, `pills`, `heart patient`, `heart problem`) to `MEDICAL_KEYWORDS`; raised `min_score` to `3.5` with `kb_no_match` gating before LLM calls; and replaced `startswith('/')` with Django's `url_has_allowed_host_and_scheme(..., allowed_hosts={request.get_host()})`.
- **What was learned:**
  Safety guardrails and redirect validators require adversarial boundary testing (plurals, out-of-domain overlap, protocol-relative URLs) rather than happy-path checks alone.

---

### 3. Bootstrap CSS Utility Assumption (`.min-w-0` / `.product-visual`), Missing Combo Product, and Retired Model Default
- **What the AI suggested or implemented:**
  1. `templates/base.html` relied on `.min-w-0` assuming Bootstrap 5.3 includes it, and `.product-visual` used `-1rem` negative margins inside `p-3 p-md-4` cards (`1.5rem` padding on `md+`).
  2. `CATALOG_ITEMS` in `operations/services.py` included 7 products while `seed_data.py` seeded 9 variants including `Starter Tasting Combo (Cold Brew + Roast 250g)`.
  3. `.env.example` and `settings.py` used `GEMINI_MODEL=gemini-2.0-flash`.
- **Why it was incorrect or suboptimal:**
  1. Bootstrap 5.3 has no `.min-w-0` utility, causing long page titles to clip the right-side topbar button on `375px` mobile screens; `.product-visual` left a `9px` inset gap on desktop `/products/`.
  2. `/products/` undercounted total orders (`878` vs `1,000` in SQLite, missing `₹97,478` revenue).
  3. `gemini-2.0-flash` returned HTTP `404` (*model no longer available*) on live API test.
- **How the issue was discovered:**
  Detected via multi-viewport browser visual inspection (`1280x800` & `375x812`), Python SQLite sum comparison (`878` vs `1,000`), and live Gemini API call verification.
- **How it was tested:**
  Re-verified edge-to-edge `.product-visual` (`304.98px` inside `306.98px` card) and `0` horizontal overflow in headless Chromium across desktop, tablet (`768x1024`), and mobile (`375x812`); added `test_create_ticket_and_product_catalog_coverage`; and ran live `eval/run_eval.py` against `gemini-2.5-flash`.
- **What correction was made:**
  Defined `.min-w-0 { min-width: 0 !important; }` and `@media (min-width: 768px) { .product-visual { margin: -1.5rem -1.5rem 1.25rem; } }` in `static/css/styles.css`; added `Starter Tasting Combo` (`CB-CMB-799`) to `CATALOG_ITEMS`; and switched default model to `gemini-2.5-flash` after querying `/v1beta/models`.
- **What was learned:**
  Never trust CSS layout, catalog completeness, or third-party model names without inspecting rendered viewports, summing against DB totals, and calling the live endpoint.

---

## B. Independent Human Decision

### Documented Architectural & Asset Decisions from Project History
- **Decision 1 (Observed in `REDESIGN_REPORT.md` & UI/UX Redesign):**
  - **What was avoided / rejected:** External or stock background video assets and unlicensed third-party media URLs during the coffeehouse UI redesign.
  - **Decision made instead:** Used lightweight CSS radial/linear-gradient fallbacks (`.page-intro`, `.product-visual`, `.chat-welcome-banner`) with `@media (prefers-reduced-motion: reduce)` support.
  - **Why it was better & trade-offs:** Avoids broken external URLs, licensing issues, and heavy video bandwidth on mobile (`375px`), trading dynamic video motion for instant load speed and accessibility.
- **Decision 2 (Personal Disagreement Note from Developer):**
  - `[MISSING EVIDENCE – Not captured in session transcripts. Developer: if you personally overruled a specific AI suggestion during development outside chat logs, add those 2–3 sentences here before final submission.]`

---

## C. Reflection
- **Where AI saved development time:** Rapidly scaffolding the Django project, 16 structured `/kb/*.json` files, the 1,000-order deterministic seeder, Bootstrap/Chart.js templates, and initial unit test boilerplate.
- **Where AI output required careful review:** Keyword retrieval scoring nuances, safety regex edge cases, UI layout alignment at `375px`/`1280px`, `.env` vs `.env.example` handling, stale `README.md` claims (such as removing the non-existent `setup.ps1` reference), and verifying live Gemini model availability.
- **How functionality was tested independently:** Executed `python manage.py check`, `makemigrations --check --dry-run`, `22` automated tests in `assistant/tests.py` and `operations/tests.py`, live 15-question `eval/run_eval.py` runs with `gemini-2.5-flash`, SQLite aggregation audits, and headless Chromium checks at `1280x800`, `768x1024`, and `375x812`.
- **What could be improved in the development workflow:** Add a lightweight CI workflow running `manage.py check`, `manage.py test`, and mobile/desktop Playwright overflow checks automatically after every edit, and capture human design decisions contemporaneously in `AI_NOTES.md`.
