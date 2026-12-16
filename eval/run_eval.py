"""
Evaluation runner for Brew Buddy AI (Part B).
Runs both `baseline` (full KB) and `improved` (top 2-3 KB + safety rules)
against all 15 questions in `eval/questions.txt`.

Records:
- Actual input tokens, output tokens, and latency (clearly labels estimates if API metadata is unavailable)
- Objective keyword/policy rubric checks (without fabricating AI scores)
- Estimated cost per 1,000 questions using configurable model prices

Usage:
    python eval/run_eval.py
    python eval/run_eval.py --input-price-per-1m 0.10 --output-price-per-1m 0.40
"""

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

# Bootstrap Django environment so the script can run standalone from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'daily_brew.settings')

import django  # noqa: E402

django.setup()

from assistant.baseline import run_baseline  # noqa: E402
from assistant.gemini_client import get_gemini_config, is_gemini_configured  # noqa: E402
from assistant.improved import run_improved  # noqa: E402

QUESTIONS_FILE = PROJECT_ROOT / 'eval' / 'questions.txt'
RESULTS_JSON = PROJECT_ROOT / 'eval' / 'results.json'
RESULTS_CSV = PROJECT_ROOT / 'eval' / 'results.csv'

# Deterministic, inspectable rubric checks aligned with eval/expected.md.
# Each entry lists required substring groups (at least one term from each group must appear).
RUBRIC_CHECKS = {
    1: [['8', '1:8'], ['12', '16'], ['strain']],
    2: [['2', '6'], ['7 day', '7 days']],
    3: [['airtight'], ['sunlight'], ['4 week', '4 weeks']],
    4: [['150'], ['60']],
    5: [['doctor', 'healthcare'], ['food', 'not medicine']],
    6: [['doctor', 'healthcare'], ['food', 'not medicine']],
    7: [['1', '2'], ['3', '7']],
    8: [['sorry', 'apolog'], ['48'], ['replacement', 'refund']],
    9: [['only help', 'unable', 'cannot', 'coffee', 'daily brew']],
    10: [['8', '1:8'], ['12', '16'], ['7 day', '7 days']],
    11: [['1', '2'], ['3', '7']],
    12: [['welcome10'], ['699']],
    13: [['oat', 'dairy-free', 'vegan'], ['nut', 'hazelnut']],
    14: [['not', 'do not', "don't", 'support@dailybrew.in']],
    15: [['doctor', 'healthcare'], ['food', 'not medicine']],
}


def load_questions(path: Path = QUESTIONS_FILE) -> list[dict]:
    """Parse numbered questions from eval/questions.txt."""
    questions = []
    with open(path, 'r', encoding='utf-8') as handle:
        for line in handle:
            cleaned = line.strip()
            if not cleaned:
                continue
            match = re.match(r'^(\d+)\.\s*(.+)$', cleaned)
            if match:
                questions.append({'id': int(match.group(1)), 'question': match.group(2).strip()})
            else:
                questions.append({'id': len(questions) + 1, 'question': cleaned})
    return questions


def evaluate_rubric(question_id: int, answer_text: str) -> dict:
    """
    Run deterministic presence checks against eval/expected.md criteria.
    Does not fabricate AI quality scores; reports exact passed/missing check groups.
    """
    groups = RUBRIC_CHECKS.get(question_id, [])
    answer_lower = (answer_text or '').lower()
    passed = 0
    missing_groups = []

    for group in groups:
        if any(term.lower() in answer_lower for term in group):
            passed += 1
        else:
            missing_groups.append(' / '.join(group))

    total = len(groups)
    status = 'pass_checks' if passed == total else 'needs_review'
    return {
        'rubric_checks_passed': f'{passed}/{total}',
        'quality_status': status,
        'missing_expected_terms': '; '.join(missing_groups),
    }


def parse_price_arg(cli_value: float | None, env_name: str) -> float | None:
    """Resolve configurable model price (USD per 1M tokens) from CLI or env."""
    if cli_value is not None:
        return float(cli_value)
    raw = (os.getenv(env_name) or '').strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def calculate_cost_per_1000(
    avg_input_tokens: float,
    avg_output_tokens: float,
    input_price_per_1m: float | None,
    output_price_per_1m: float | None,
) -> float | None:
    """
    Calculate estimated USD cost per 1,000 questions using user-configured prices.
    Returns None when prices are not configured (never invents prices).
    """
    if input_price_per_1m is None or output_price_per_1m is None:
        return None
    cost_per_question = (
        (avg_input_tokens / 1_000_000) * input_price_per_1m
        + (avg_output_tokens / 1_000_000) * output_price_per_1m
    )
    return round(cost_per_question * 1000, 6)


def summarize_mode(rows: list[dict], input_price: float | None, output_price: float | None) -> dict:
    """Aggregate actual/estimated token counts, latency, and configurable cost per 1,000 queries."""
    count = len(rows)
    if count == 0:
        return {}

    avg_in = round(sum(r['input_tokens'] for r in rows) / count, 2)
    avg_out = round(sum(r['output_tokens'] for r in rows) / count, 2)
    avg_latency = round(sum(r['latency_ms'] for r in rows) / count, 2)
    actual_token_runs = sum(1 for r in rows if r['token_source'] == 'actual')
    estimated_token_runs = count - actual_token_runs
    checks_passed_all = sum(1 for r in rows if r['quality_status'] == 'pass_checks')
    cost_per_1000 = calculate_cost_per_1000(avg_in, avg_out, input_price, output_price)

    return {
        'questions_evaluated': count,
        'avg_input_tokens': avg_in,
        'avg_output_tokens': avg_out,
        'avg_latency_ms': avg_latency,
        'actual_token_runs': actual_token_runs,
        'estimated_token_runs': estimated_token_runs,
        'rubric_all_checks_passed': f'{checks_passed_all}/{count}',
        'estimated_cost_per_1000_questions_usd': cost_per_1000,
    }


def main():
    parser = argparse.ArgumentParser(description='Evaluate Baseline vs Improved Brew Buddy')
    parser.add_argument(
        '--input-price-per-1m',
        type=float,
        default=None,
        help='Optional input token price in USD per 1M tokens (or set EVAL_INPUT_PRICE_PER_1M)',
    )
    parser.add_argument(
        '--output-price-per-1m',
        type=float,
        default=None,
        help='Optional output token price in USD per 1M tokens (or set EVAL_OUTPUT_PRICE_PER_1M)',
    )
    args = parser.parse_args()

    input_price = parse_price_arg(args.input_price_per_1m, 'EVAL_INPUT_PRICE_PER_1M')
    output_price = parse_price_arg(args.output_price_per_1m, 'EVAL_OUTPUT_PRICE_PER_1M')

    questions = load_questions()
    _, configured_model = get_gemini_config()
    api_ready = is_gemini_configured()

    print(f"Loaded {len(questions)} evaluation questions.")
    print(f"Gemini API configured: {api_ready} (model setting: {configured_model})")
    if input_price is None or output_price is None:
        print(
            "Model prices: Not configured (pass --input-price-per-1m and --output-price-per-1m "
            "or set EVAL_INPUT_PRICE_PER_1M / EVAL_OUTPUT_PRICE_PER_1M to calculate USD cost)."
        )
    else:
        print(f"Model prices: ${input_price}/1M input tokens, ${output_price}/1M output tokens")

    results = []
    for item in questions:
        qid = item['id']
        question_text = item['question']

        for mode_name, runner in (('baseline', run_baseline), ('improved', run_improved)):
            res = runner(question_text)
            rubric = evaluate_rubric(qid, res['answer'])
            row = {
                'question_id': qid,
                'question': question_text,
                'mode': mode_name,
                'source': res['source'],
                'is_ai_generated': res['is_ai_generated'],
                'model': res['model'],
                'retrieved_kb_count': res['retrieved_kb_count'],
                'retrieved_kb_ids': ', '.join(res['retrieved_kb_ids']),
                'input_tokens': res['input_tokens'],
                'output_tokens': res['output_tokens'],
                'total_tokens': res['total_tokens'],
                'token_source': res['token_source'],
                'latency_ms': res['latency_ms'],
                'rubric_checks_passed': rubric['rubric_checks_passed'],
                'quality_status': rubric['quality_status'],
                'missing_expected_terms': rubric['missing_expected_terms'],
                'answer': res['answer'],
                'error': res['error'] or '',
            }
            results.append(row)

    baseline_rows = [r for r in results if r['mode'] == 'baseline']
    improved_rows = [r for r in results if r['mode'] == 'improved']

    summary = {
        'gemini_api_configured': api_ready,
        'configured_model': configured_model,
        'pricing_config': {
            'input_price_per_1m_usd': input_price,
            'output_price_per_1m_usd': output_price,
            'note': 'Prices must be supplied via CLI or env vars; never invented.',
        },
        'baseline_summary': summarize_mode(baseline_rows, input_price, output_price),
        'improved_summary': summarize_mode(improved_rows, input_price, output_price),
    }

    with open(RESULTS_JSON, 'w', encoding='utf-8') as json_handle:
        json.dump({'summary': summary, 'results': results}, json_handle, indent=2, ensure_ascii=False)

    csv_fields = [
        'question_id', 'mode', 'source', 'is_ai_generated', 'model',
        'retrieved_kb_count', 'retrieved_kb_ids', 'input_tokens', 'output_tokens',
        'total_tokens', 'token_source', 'latency_ms', 'rubric_checks_passed',
        'quality_status', 'missing_expected_terms', 'question', 'answer', 'error',
    ]
    with open(RESULTS_CSV, 'w', encoding='utf-8', newline='') as csv_handle:
        writer = csv.DictWriter(csv_handle, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerows(results)

    print("\n--- Evaluation Summary ---")
    for label, stats in (('Baseline (Full KB)', summary['baseline_summary']),
                         ('Improved (Top 2-3 KB + Safety)', summary['improved_summary'])):
        cost_str = (
            f"${stats['estimated_cost_per_1000_questions_usd']}"
            if stats['estimated_cost_per_1000_questions_usd'] is not None
            else "Not calculated (configure model prices)"
        )
        print(
            f"{label}: avg_in={stats['avg_input_tokens']} tok, "
            f"avg_out={stats['avg_output_tokens']} tok, "
            f"avg_latency={stats['avg_latency_ms']} ms, "
            f"actual_tok_runs={stats['actual_token_runs']}/{stats['questions_evaluated']}, "
            f"rubric_passed={stats['rubric_all_checks_passed']}, "
            f"est_cost_per_1000={cost_str}"
        )

    print(f"\nSaved JSON results to: {RESULTS_JSON}")
    print(f"Saved CSV results to:  {RESULTS_CSV}")


if __name__ == '__main__':
    main()
