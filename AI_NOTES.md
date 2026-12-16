# AI_NOTES.md – Engineering Review & AI-Assisted Development Log

This log documents actual issues discovered in AI-generated code or configuration during development, evaluation, and QA testing of **Daily Brew – Smart Operations Platform**, along with a developer decision overriding an AI suggestion.

---

## Three Actual AI Mistakes Caught and Fixed

### 1. Keyword Retrieval Missed Damaged/Leaking Return Policy on Q8
- **What the AI generated or suggested:**
  In the initial `/kb` entries and `assistant/kb_loader.py`, `retrieve_relevant_kb()` scored `03_cold_brew_recipe`, `01_cold_brew_storage`, and `07_product_catalog_cold_brew` higher than `12_returns_refunds_damaged_items` when asked *"This is ridiculous and unacceptable! My cold brew bottle arrived leaking and ruined my package—I am furious!"* because `"cold brew"` and `"bottle"` matched multiple product/recipe entries.
- **How it was detected:**
  Running `python eval/run_eval.py` flagged `question_id: 8` (`mode: improved`) as `needs_review` with `missing_expected_terms: 48; replacement / refund` and `retrieved_kb_ids: 03_cold_brew_recipe, 01_cold_brew_storage, 07_product_catalog_cold_brew`.
- **How it was fixed:**
  Added `"leaked"`, `"ruined"`, `"package"`, and `"bottle"` keywords to `kb/12_returns_refunds_damaged_items.json` and added `leaked`/`ruined` mappings in `SYNONYM_MAP` inside `assistant/kb_loader.py`. Re-running `eval/run_eval.py` raised Improved rubric checks to `15/15`.

---

### 2. Medical Safety Regex Missed Plural Terms & Weak Single-Token Retrieval Matched Out-of-KB Queries
- **What the AI generated or suggested:**
  `assistant/safety.py` used exact word-boundary keywords (`\bmedication\b`, `'heart condition'`), which failed to match `"medications"` or `"heart patient"`. In addition, `retrieve_relevant_kb()` used `min_score = 2.0`, causing `"Do you sell tea bags or matcha powder?"` to falsely retrieve `02_beans_storage` via the incidental token `"powder"` (`score = 3.5`).
- **How it was detected:**
  Caught during QA review by adding regression tests in `assistant/tests.py` (`test_medical_safety_rule_triggers_for_pregnancy_and_heart` and `test_unsupported_out_of_kb_question_is_handled_honestly`). Also caught an open-redirect pattern (`next_url.startswith('/')`) in `operations/views.py` during the same QA pass.
- **How it was fixed:**
  Expanded `MEDICAL_KEYWORDS` in `assistant/safety.py` with plural and cardiac phrasing (`medications`, `medicines`, `tablets`, `pills`, `heart patient`, `heart problem`), raised `min_score` to `3.0` in `assistant/kb_loader.py` alongside `UNSUPPORTED_HINTS` in `assistant/improved.py`, and replaced `next_url.startswith('/')` with `url_has_allowed_host_and_scheme` in `operations/views.py`. All 18 tests pass.

---

### 3. 375px Mobile Topbar Overflow (`.min-w-0` Missing in Bootstrap 5.3) & Retired Gemini Model Default
- **What the AI generated or suggested:**
  1. `templates/base.html` used Bootstrap class `min-w-0` on the topbar title flex container without defining `.min-w-0` in CSS (Bootstrap 5.3 does not include `.min-w-0` by default).
  2. `.env.example` and `daily_brew/settings.py` used `GEMINI_MODEL=gemini-2.0-flash`.
- **How it was detected:**
  1. Visual browser inspection at `375x812` showed long titles (`"Brew Buddy AI Customer Assistant"`, `"Customer Support Tickets"`, `"Brew Buddy Evaluation Results"`) pushing the right-side `"Brew Buddy"` button past `375px` and clipping it. Also, `"Order ID"` and `"Date"` wrapped across 2 lines in the desktop Overview table.
  2. Live API verification with the configured `.env` key returned `HTTP 404` stating `models/gemini-2.0-flash` was no longer available.
- **How it was fixed:**
  1. Defined `.min-w-0 { min-width: 0 !important; }` in `static/css/styles.css`, added `flex-grow-1 overflow-hidden` in `templates/base.html`, and added `text-nowrap` to Overview table `Order ID` and `Date` cells—verified clean at both `375x812` and `1280x800` in the browser.
  2. Queried `/v1beta/models` for available models and updated the default to `gemini-2.5-flash` across `.env`, `.env.example`, `daily_brew/settings.py`, and `assistant/gemini_client.py`, then verified live `eval/run_eval.py` (`0` errors).

---

## Decision Where I Disagreed With an AI Suggestion

### Rejected Suggestion: `[TO BE COMPLETED BY AUTHOR – Decision Title]`
- **What the AI suggested:**
  `[TODO: Describe the specific suggestion or architecture choice you disagreed with.]`
- **Why I disagreed:**
  `[TODO: Explain your reasoning.]`
- **What I chose instead:**
  `[TODO: State what was implemented instead.]`
