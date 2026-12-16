"""
Baseline Brew Buddy Assistant.
Sends the ENTIRE knowledge base to the LLM on every request.
Preserved as the reference baseline for token, latency, and cost comparison
against the improved keyword-retrieval assistant.
"""

import time

from .gemini_client import call_gemini, estimate_tokens, is_gemini_configured
from .kb_loader import format_kb_entries, load_kb_entries, retrieve_relevant_kb

BASELINE_SYSTEM_INSTRUCTION = (
    "You are Brew Buddy, a helpful customer assistant for Daily Brew coffee shop. "
    "Answer the customer's question using the Daily Brew Knowledge Base provided below. "
    "Keep your answer concise and helpful."
)


def _build_baseline_fallback(question: str, all_entries: list[dict]) -> str:
    """
    Deterministic fallback when Gemini API key is not configured or unreachable.
    Clearly non-AI-generated; searches loaded KB entries directly.
    """
    matches = retrieve_relevant_kb(question, entries=all_entries, top_k=2, min_score=2.0)
    if not matches:
        return (
            "[Local Fallback - Not AI-Generated] I could not find an exact match in the "
            "Daily Brew knowledge base. Please configure GEMINI_API_KEY for full LLM responses, "
            "or contact support@dailybrew.in."
        )
    summary_parts = [f"- {doc['title']}: {doc['content']}" for doc in matches]
    return (
        "[Local Fallback - Not AI-Generated] Relevant Daily Brew knowledge base info:\n"
        + '\n'.join(summary_parts)
    )


def run_baseline(question: str, history: list[dict] | None = None) -> dict:
    """
    Execute the baseline assistant by embedding ALL KB entries in the prompt.
    Returns a standardized response dict with token counts and latency.
    """
    start_time = time.perf_counter()
    all_entries = load_kb_entries()
    full_kb_text = format_kb_entries(all_entries)
    kb_ids = [entry.get('id', '') for entry in all_entries]

    history_text = ''
    if history:
        recent = history[-4:]
        history_lines = [f"{msg['role'].title()}: {msg['content']}" for msg in recent]
        history_text = 'Recent Conversation:\n' + '\n'.join(history_lines) + '\n\n'

    prompt = (
        f"FULL DAILY BREW KNOWLEDGE BASE:\n{full_kb_text}\n\n"
        f"{history_text}"
        f"Customer Question: {question}"
    )

    if is_gemini_configured():
        result = call_gemini(prompt=prompt, system_instruction=BASELINE_SYSTEM_INSTRUCTION)
        if result['ok']:
            return {
                'answer': result['text'],
                'mode': 'baseline',
                'source': 'gemini',
                'is_ai_generated': True,
                'model': result['model'],
                'retrieved_kb_ids': kb_ids,
                'retrieved_kb_count': len(kb_ids),
                'input_tokens': result['input_tokens'],
                'output_tokens': result['output_tokens'],
                'total_tokens': result['total_tokens'],
                'token_source': result['token_source'],
                'latency_ms': result['latency_ms'],
                'error': None,
            }
        # API call failed -> fall back cleanly with error noted
        fallback_text = _build_baseline_fallback(question, all_entries)
        total_ms = round((time.perf_counter() - start_time) * 1000, 2)
        out_tokens = estimate_tokens(fallback_text)
        return {
            'answer': fallback_text,
            'mode': 'baseline',
            'source': 'fallback',
            'is_ai_generated': False,
            'model': result['model'],
            'retrieved_kb_ids': kb_ids,
            'retrieved_kb_count': len(kb_ids),
            'input_tokens': result['input_tokens'],
            'output_tokens': out_tokens,
            'total_tokens': result['input_tokens'] + out_tokens,
            'token_source': 'estimated',
            'latency_ms': total_ms,
            'error': result['error'],
        }

    # No API key configured -> deterministic local fallback
    fallback_text = _build_baseline_fallback(question, all_entries)
    total_ms = round((time.perf_counter() - start_time) * 1000, 2)
    in_tokens = estimate_tokens(BASELINE_SYSTEM_INSTRUCTION + '\n' + prompt)
    out_tokens = estimate_tokens(fallback_text)
    return {
        'answer': fallback_text,
        'mode': 'baseline',
        'source': 'fallback',
        'is_ai_generated': False,
        'model': 'fallback-local',
        'retrieved_kb_ids': kb_ids,
        'retrieved_kb_count': len(kb_ids),
        'input_tokens': in_tokens,
        'output_tokens': out_tokens,
        'total_tokens': in_tokens + out_tokens,
        'token_source': 'estimated',
        'latency_ms': total_ms,
        'error': 'GEMINI_API_KEY is not configured.',
    }
