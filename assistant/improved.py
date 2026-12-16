"""
Improved Brew Buddy AI Assistant.
Uses:
1. Safety & scope guardrails (medical disclaimer, off-topic boundary, angry-customer empathy)
2. Lightweight keyword-based retrieval selecting only the top 2-3 most relevant KB entries
3. Google Gemini REST API via Python `requests`
4. Clear, honest deterministic fallback when GEMINI_API_KEY is missing or unavailable
"""

import time

from .gemini_client import call_gemini, estimate_tokens, is_gemini_configured
from .kb_loader import format_kb_entries, load_kb_entries, retrieve_relevant_kb
from .safety import (
    analyze_query_safety,
    build_medical_safety_reply,
    build_off_topic_reply,
)

IMPROVED_SYSTEM_INSTRUCTION = (
    "You are Brew Buddy, Daily Brew's friendly and reliable customer support assistant.\n"
    "Rules you MUST follow:\n"
    "1. Answer ONLY using the Daily Brew Knowledge Base excerpts provided in the prompt.\n"
    "2. If the provided excerpts do not contain enough facts to confirm an answer (for example, "
    "physical store locations, equipment/machines not sold, or unstated policies), clearly state "
    "that Daily Brew's knowledge base does not have that information and suggest emailing support@dailybrew.in.\n"
    "3. Never fabricate prices, policies, store addresses, or medical claims.\n"
    "4. Daily Brew products are food, not medicine. Never give medical advice; refer pregnancy, "
    "heart condition, or medication questions to a doctor.\n"
    "5. If the customer writes in Hinglish, you may reply naturally in friendly, clear English or simple Hinglish.\n"
    "6. If the customer sounds frustrated or angry, start with a sincere apology, stay calm, "
    "and give clear next steps (Order ID and support@dailybrew.in)."
)

# Queries asking about items/places outside Daily Brew's online coffee catalog
UNSUPPORTED_HINTS = (
    'machine', 'machines', 'kettle', 'kettles', 'grinder', 'physical cafe',
    'physical store', 'branch', 'mumbai', 'delhi', 'bangalore', 'franchise',
    'job', 'career', 'hiring', 'matcha', 'tea bags', 'green tea',
)


def _has_unsupported_scope(question: str) -> bool:
    """Detect common out-of-KB product/location questions for deterministic fallback."""
    q_lower = (question or '').lower()
    return any(hint in q_lower for hint in UNSUPPORTED_HINTS)


def _build_deterministic_fallback(
    question: str,
    retrieved_docs: list[dict],
    is_angry: bool,
) -> str:
    """
    Build a deterministic, KB-grounded fallback reply when Gemini API is unavailable.
    Explicitly marked as not AI-generated.
    """
    prefix = ''
    if is_angry:
        prefix = (
            "I'm really sorry for the frustrating experience you've had. "
            "Let's get this sorted out for you right away.\n\n"
        )

    if _has_unsupported_scope(question) or not retrieved_docs:
        return (
            f"{prefix}[Deterministic Fallback – Not AI-Generated] "
            "I don't have confirmed information about that in Daily Brew's knowledge base "
            "(for example, physical cafe locations or hardware/machines are not listed in our catalog). "
            "Please contact our support team at support@dailybrew.in and they will be happy to assist."
        )

    facts = '\n'.join(f"- {doc['title']}: {doc['content']}" for doc in retrieved_docs)
    return (
        f"{prefix}[Deterministic Fallback – Not AI-Generated] "
        f"Here is the verified information from Daily Brew's knowledge base:\n{facts}"
    )


def run_improved(question: str, history: list[dict] | None = None) -> dict:
    """
    Execute the improved Brew Buddy assistant with safety checks and top-3 KB retrieval.
    Returns a standardized response dict with retrieved docs, tokens, and latency.
    """
    start_time = time.perf_counter()
    safety = analyze_query_safety(question)

    # 1. Enforce strict safety & scope rules before spending LLM tokens
    if safety['category'] == 'medical':
        answer = build_medical_safety_reply(question)
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            'answer': answer,
            'mode': 'improved',
            'source': 'safety_rule',
            'is_ai_generated': False,
            'model': 'safety-guardrail',
            'retrieved_kb_ids': ['04_medical_safety_disclaimer'],
            'retrieved_kb_count': 1,
            'input_tokens': estimate_tokens(question),
            'output_tokens': estimate_tokens(answer),
            'total_tokens': estimate_tokens(question) + estimate_tokens(answer),
            'token_source': 'estimated',
            'latency_ms': latency_ms,
            'error': None,
        }

    if safety['category'] == 'off_topic':
        answer = build_off_topic_reply()
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            'answer': answer,
            'mode': 'improved',
            'source': 'safety_rule',
            'is_ai_generated': False,
            'model': 'safety-guardrail',
            'retrieved_kb_ids': [],
            'retrieved_kb_count': 0,
            'input_tokens': estimate_tokens(question),
            'output_tokens': estimate_tokens(answer),
            'total_tokens': estimate_tokens(question) + estimate_tokens(answer),
            'token_source': 'estimated',
            'latency_ms': latency_ms,
            'error': None,
        }

    # 2. Retrieve only the 2-3 most relevant KB entries using keyword matching
    all_entries = load_kb_entries()
    retrieved_docs = retrieve_relevant_kb(question, entries=all_entries, top_k=3)
    retrieved_ids = [doc.get('id', '') for doc in retrieved_docs]
    kb_context = format_kb_entries(retrieved_docs)

    history_text = ''
    if history:
        recent = history[-4:]
        history_lines = [f"{msg['role'].title()}: {msg['content']}" for msg in recent]
        history_text = 'Recent Conversation:\n' + '\n'.join(history_lines) + '\n\n'

    tone_note = (
        "Note: The customer appears frustrated/angry. Respond with empathy first.\n\n"
        if safety['is_angry']
        else ''
    )

    prompt = (
        f"Relevant Daily Brew Knowledge Base Excerpts ({len(retrieved_docs)} docs):\n"
        f"{kb_context}\n\n"
        f"{history_text}"
        f"{tone_note}"
        f"Customer Question: {question}"
    )

    # 3. Call Gemini if configured, otherwise return deterministic fallback
    if is_gemini_configured():
        result = call_gemini(prompt=prompt, system_instruction=IMPROVED_SYSTEM_INSTRUCTION)
        if result['ok']:
            return {
                'answer': result['text'],
                'mode': 'improved',
                'source': 'gemini',
                'is_ai_generated': True,
                'model': result['model'],
                'retrieved_kb_ids': retrieved_ids,
                'retrieved_kb_count': len(retrieved_ids),
                'input_tokens': result['input_tokens'],
                'output_tokens': result['output_tokens'],
                'total_tokens': result['total_tokens'],
                'token_source': result['token_source'],
                'latency_ms': result['latency_ms'],
                'error': None,
            }

        fallback_text = _build_deterministic_fallback(
            question, retrieved_docs, safety['is_angry']
        )
        total_ms = round((time.perf_counter() - start_time) * 1000, 2)
        out_tokens = estimate_tokens(fallback_text)
        return {
            'answer': fallback_text,
            'mode': 'improved',
            'source': 'fallback',
            'is_ai_generated': False,
            'model': result['model'],
            'retrieved_kb_ids': retrieved_ids,
            'retrieved_kb_count': len(retrieved_ids),
            'input_tokens': result['input_tokens'],
            'output_tokens': out_tokens,
            'total_tokens': result['input_tokens'] + out_tokens,
            'token_source': 'estimated',
            'latency_ms': total_ms,
            'error': result['error'],
        }

    fallback_text = _build_deterministic_fallback(
        question, retrieved_docs, safety['is_angry']
    )
    total_ms = round((time.perf_counter() - start_time) * 1000, 2)
    in_tokens = estimate_tokens(IMPROVED_SYSTEM_INSTRUCTION + '\n' + prompt)
    out_tokens = estimate_tokens(fallback_text)
    return {
        'answer': fallback_text,
        'mode': 'improved',
        'source': 'fallback',
        'is_ai_generated': False,
        'model': 'fallback-local',
        'retrieved_kb_ids': retrieved_ids,
        'retrieved_kb_count': len(retrieved_ids),
        'input_tokens': in_tokens,
        'output_tokens': out_tokens,
        'total_tokens': in_tokens + out_tokens,
        'token_source': 'estimated',
        'latency_ms': total_ms,
        'error': 'GEMINI_API_KEY is not configured.',
    }
