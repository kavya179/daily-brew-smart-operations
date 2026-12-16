"""
Improved Brew Buddy AI Assistant.
Uses:
1. Natural greeting/thanks handling and strict medical/off-topic safety guardrails
2. Live read-only SQLite order lookup when sufficient Order ID / AWB / phone is provided
3. Follow-up context resolution + keyword retrieval selecting only relevant KB entries
4. Relevance/confidence threshold refusing unsupported queries without hallucinating
5. Google Gemini REST API via `requests` with helpful deterministic fallback
"""

import re
import time

from operations.models import Order
from operations.services import search_orders

from .gemini_client import call_gemini, estimate_tokens, is_gemini_configured
from .kb_loader import format_kb_entries, load_kb_entries, retrieve_relevant_kb
from .safety import (
    analyze_query_safety,
    build_greeting_reply,
    build_medical_safety_reply,
    build_off_topic_reply,
    build_thanks_reply,
    detect_greeting_or_thanks,
)

IMPROVED_SYSTEM_INSTRUCTION = (
    "You are Brew Buddy, Daily Brew's friendly and reliable customer support assistant.\n"
    "Rules you MUST follow:\n"
    "1. Answer ONLY using the Daily Brew Knowledge Base excerpts provided in the prompt.\n"
    "2. If the provided excerpts do not contain enough facts to confirm an answer (for example, "
    "physical store locations, equipment/machines not sold, or unstated policies), clearly state "
    "that Daily Brew's knowledge base does not have that information and suggest emailing support@dailybrew.in.\n"
    "3. Never fabricate prices, policies, store addresses, order statuses, or medical claims.\n"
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

FOLLOW_UP_PRONOUNS = {
    'it', 'its', 'that', 'this', 'they', 'them', 'their', 'those',
    'more', 'details', 'explain', 'iska', 'iske', 'iski', 'woh', 'usme',
}

ORDER_ID_RE = re.compile(r'\b(DB-\d+)\b', re.IGNORECASE)
AWB_RE = re.compile(r'\b((?:DLV|BLD|XPB|SFX)\d+)\b', re.IGNORECASE)
PHONE_RE = re.compile(r'(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{4}[\s-]?\d{5})(?!\d)')


def _has_unsupported_scope(question: str) -> bool:
    """Detect common out-of-KB product/location questions."""
    q_lower = (question or '').lower()
    return any(hint in q_lower for hint in UNSUPPORTED_HINTS)


def _extract_order_identifier(question: str) -> str | None:
    """
    Extract an explicit Order ID (DB-XXXX), courier AWB, or 10-digit phone number
    so Brew Buddy only queries SQLite when sufficient order info is provided.
    """
    text = question or ''
    order_match = ORDER_ID_RE.search(text)
    if order_match:
        return order_match.group(1).upper()

    awb_match = AWB_RE.search(text)
    if awb_match:
        return awb_match.group(1).upper()

    phone_match = PHONE_RE.search(text)
    if phone_match:
        return re.sub(r'\D', '', phone_match.group(1))

    return None


def _build_retrieval_query(question: str, history: list[dict] | None) -> str:
    """
    Expand short or pronoun-based follow-up questions using the previous user turn
    so KB retrieval stays accurate across multi-turn chats.
    """
    if not history:
        return question

    words = re.findall(r'[a-z0-9]+', (question or '').lower())
    is_follow_up = len(words) <= 4 or any(w in FOLLOW_UP_PRONOUNS for w in words)
    if not is_follow_up:
        return question

    for msg in reversed(history):
        if msg.get('role') == 'user' and msg.get('content'):
            return f"{msg['content']} {question}"
    return question


def _format_order_lookup_reply(identifier: str, is_angry: bool) -> str:
    """
    Query actual Order records from SQLite and return a grounded, factual response.
    Never invents order fields, ETAs, or courier details.
    """
    prefix = (
        "I'm really sorry for any frustration or delay with your order.\n\n"
        if is_angry
        else ''
    )
    orders = list(search_orders(identifier)[:3])

    if not orders:
        return (
            f"{prefix}I checked Daily Brew's order database for `{identifier}`, "
            "but I couldn't find any matching order.\n\n"
            "Could you double-check your Order ID (for example `DB-10001`), AWB tracking number, "
            "or the 10-digit phone number used at checkout? If you still need help, please email "
            "support@dailybrew.in with your payment reference."
        )

    lines = []
    for order in orders:
        detail = (
            f"- **{order.order_id}** ({order.status}) — {order.product_summary} | "
            f"₹{order.total_amount} | Placed: {order.created_at.strftime('%d %b %Y')}"
        )
        if order.courier_name or order.awb_number:
            courier = order.courier_name or 'Courier pending'
            awb = order.awb_number or 'AWB pending'
            detail += f" | {courier} (AWB: {awb})"
        if order.shipped_at:
            detail += f" | Shipped: {order.shipped_at.strftime('%d %b %Y')}"
        if order.is_delayed_shipment:
            detail += " | Note: Shipped over 7 days ago and not yet marked delivered"
        lines.append(detail)

    latest = orders[0]
    if latest.status == Order.STATUS_PACKED:
        guidance = (
            "Your latest order is currently Packed and being prepared for dispatch "
            "(orders normally ship within 1–2 business days)."
        )
    elif latest.status == Order.STATUS_SHIPPED and latest.is_delayed_shipment:
        guidance = (
            "Your shipment has been in transit for more than 7 days. Please share your email or "
            "contact support@dailybrew.in so our team can prioritize courier follow-up."
        )
    elif latest.status == Order.STATUS_SHIPPED:
        guidance = "Standard delivery normally takes 3–7 business days depending on your pincode."
    elif latest.status == Order.STATUS_DELIVERED:
        guidance = (
            "Your latest order is marked Delivered. If you haven't located it yet, please check "
            "with household members/security or reply within 48 hours at support@dailybrew.in."
        )
    else:
        guidance = (
            "This shipment is marked Returned. Let us know or email support@dailybrew.in if you "
            "would prefer a re-shipment or a refund."
        )

    header = (
        f"Here is the latest order found in Daily Brew's records for `{identifier}`:"
        if len(orders) == 1
        else f"Here are the {len(orders)} most recent orders found for `{identifier}` (newest first):"
    )
    return f"{prefix}{header}\n" + '\n'.join(lines) + f"\n\n{guidance}"


def _build_unavailable_reply(is_angry: bool) -> str:
    """Honest response when KB confidence threshold is not met or topic is unsupported."""
    prefix = (
        "I'm really sorry for the frustrating experience you've had.\n\n"
        if is_angry
        else ''
    )
    return (
        f"{prefix}I don't have confirmed information about that in Daily Brew's knowledge base "
        "(for example, physical store locations, brewing hardware/machines, or unstated items are not listed).\n\n"
        "Could you clarify if you're asking about:\n"
        "- Daily Brew cold brew bottles, roasted beans, or instant coffee\n"
        "- Brewing recipes, storage guidelines, caffeine content, or offers\n"
        "- Checking an order status (please share your `DB-XXXX` Order ID or 10-digit phone number)\n\n"
        "For anything else, please contact support@dailybrew.in."
    )


def _build_deterministic_fallback(
    question: str,
    retrieved_docs: list[dict],
    is_angry: bool,
) -> str:
    """
    Build a deterministic, KB-grounded fallback reply when Gemini API is unavailable.
    Explicitly marked as not AI-generated and includes a helpful clarification prompt.
    """
    prefix = ''
    if is_angry:
        prefix = (
            "I'm really sorry for the frustrating experience you've had. "
            "Let's get this sorted out for you right away.\n\n"
        )

    if _has_unsupported_scope(question) or not retrieved_docs:
        return f"[Deterministic Fallback – Not AI-Generated] {_build_unavailable_reply(is_angry)}"

    facts = '\n'.join(f"- {doc['title']}: {doc['content']}" for doc in retrieved_docs)
    q_lower = (question or '').lower()
    if any(word in q_lower for word in ('order', 'track', 'delivery', 'ship', 'late', 'delay', 'nahi aaya')):
        clarification = (
            "\n\nIf you'd like me to check a specific order right now, please reply with your "
            "Order ID (e.g. `DB-10001`) or 10-digit phone number."
        )
    else:
        clarification = (
            "\n\nWould you like any further details on our recipes, pricing, offers, or an order?"
        )

    return (
        f"{prefix}[Deterministic Fallback – Not AI-Generated] "
        f"Here is the verified information from Daily Brew's knowledge base:\n{facts}"
        f"{clarification}"
    )


def run_improved(question: str, history: list[dict] | None = None) -> dict:
    """
    Execute the improved Brew Buddy assistant with greetings, safety checks,
    live SQLite order lookup, follow-up resolution, and top-3 KB retrieval.
    """
    start_time = time.perf_counter()

    # 1. Handle natural greetings and polite thanks cleanly
    social_intent = detect_greeting_or_thanks(question)
    if social_intent in ('greeting', 'thanks'):
        answer = build_greeting_reply() if social_intent == 'greeting' else build_thanks_reply()
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            'answer': answer,
            'mode': 'improved',
            'source': 'greeting',
            'is_ai_generated': False,
            'model': 'conversational-rule',
            'retrieved_kb_ids': [],
            'retrieved_kb_count': 0,
            'input_tokens': estimate_tokens(question),
            'output_tokens': estimate_tokens(answer),
            'total_tokens': estimate_tokens(question) + estimate_tokens(answer),
            'token_source': 'estimated',
            'latency_ms': latency_ms,
            'error': None,
        }

    # 2. Enforce strict safety & scope rules before spending LLM tokens
    safety = analyze_query_safety(question)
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

    # 3. Live SQLite order lookup when sufficient Order ID / AWB / phone is supplied
    order_identifier = _extract_order_identifier(question)
    if order_identifier:
        answer = _format_order_lookup_reply(order_identifier, safety['is_angry'])
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            'answer': answer,
            'mode': 'improved',
            'source': 'order_lookup',
            'is_ai_generated': False,
            'model': 'sqlite-order-lookup',
            'retrieved_kb_ids': [],
            'retrieved_kb_count': 0,
            'input_tokens': estimate_tokens(question),
            'output_tokens': estimate_tokens(answer),
            'total_tokens': estimate_tokens(question) + estimate_tokens(answer),
            'token_source': 'estimated',
            'latency_ms': latency_ms,
            'error': None,
        }

    # 4. Retrieve only relevant KB entries (expanding short follow-ups with prior turn)
    all_entries = load_kb_entries()
    retrieval_query = _build_retrieval_query(question, history)
    retrieved_docs = retrieve_relevant_kb(retrieval_query, entries=all_entries, top_k=3)
    retrieved_ids = [doc.get('id', '') for doc in retrieved_docs]

    # 5. Relevance/confidence threshold: refuse unsupported questions without calling LLM
    if _has_unsupported_scope(question) or not retrieved_docs:
        answer = _build_unavailable_reply(safety['is_angry'])
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            'answer': answer,
            'mode': 'improved',
            'source': 'kb_no_match',
            'is_ai_generated': False,
            'model': 'confidence-threshold',
            'retrieved_kb_ids': [],
            'retrieved_kb_count': 0,
            'input_tokens': estimate_tokens(question),
            'output_tokens': estimate_tokens(answer),
            'total_tokens': estimate_tokens(question) + estimate_tokens(answer),
            'token_source': 'estimated',
            'latency_ms': latency_ms,
            'error': None,
        }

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

    # 6. Call Gemini if configured, otherwise return deterministic fallback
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
