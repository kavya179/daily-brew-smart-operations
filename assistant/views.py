"""Views and JSON API endpoints for Part B – Brew Buddy AI Customer Assistant."""

import json
from pathlib import Path

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from operations.services import get_dashboard_metrics, get_sales_and_order_analytics

from .baseline import run_baseline
from .gemini_client import get_gemini_config, is_gemini_configured
from .improved import run_improved
from .kb_loader import load_kb_entries
from .models import ChatMessage


def _get_session_key(request) -> str:
    """Ensure the visitor has a Django session key for storing chat history."""
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key


@require_GET
def chat_view(request):
    """Render the Brew Buddy chat interface with persistent session history."""
    session_key = _get_session_key(request)
    chat_messages = ChatMessage.objects.filter(session_key=session_key)
    _, gemini_model = get_gemini_config()
    kb_entries = load_kb_entries()

    sample_questions = [
        'How do I make cold brew at home?',
        'How long can I store opened cold brew?',
        'How much caffeine is in 200ml cold brew vs instant coffee?',
        'I am pregnant, is cold brew safe for me daily?',
        'My order has not arrived after 6 days. What should I do?',
        'Cold brew ghar pe kaise banaye?',
        'Who will win the IPL match tonight?',
    ]

    context = {
        'chat_messages': chat_messages,
        'gemini_configured': is_gemini_configured(),
        'gemini_model': gemini_model,
        'kb_count': len(kb_entries),
        'sample_questions': sample_questions,
    }
    return render(request, 'assistant/chat.html', context)


@require_POST
def chat_api_view(request):
    """Handle an AJAX chat turn, persist to SQLite, and return assistant metadata."""
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid JSON request body.'}, status=400)

    question = (payload.get('question') or '').strip()
    mode = (payload.get('mode') or 'improved').strip().lower()
    if mode not in ('improved', 'baseline'):
        mode = 'improved'

    if not question:
        return JsonResponse({'error': 'Please enter a question for Brew Buddy.'}, status=400)

    if len(question) > 1000:
        return JsonResponse(
            {'error': 'Question is too long (maximum 1000 characters).'},
            status=400,
        )

    session_key = _get_session_key(request)
    recent_rows = list(
        ChatMessage.objects.filter(session_key=session_key).order_by('-created_at', '-id')[:6]
    )
    history = [
        {'role': row.role, 'content': row.content}
        for row in reversed(recent_rows)
    ]

    # Save the customer message first
    ChatMessage.objects.create(
        session_key=session_key,
        role='user',
        mode=mode,
        source='user',
        is_ai_generated=False,
        content=question,
    )

    # Run either Improved (top 2-3 KB + safety) or Baseline (full KB)
    result = run_baseline(question, history=history) if mode == 'baseline' else run_improved(question, history=history)

    assistant_msg = ChatMessage.objects.create(
        session_key=session_key,
        role='assistant',
        mode=result['mode'],
        source=result['source'],
        is_ai_generated=result['is_ai_generated'],
        content=result['answer'],
        retrieved_kb_ids=result['retrieved_kb_ids'],
        input_tokens=result['input_tokens'],
        output_tokens=result['output_tokens'],
        token_source=result['token_source'],
        latency_ms=result['latency_ms'],
    )

    return JsonResponse({
        'id': assistant_msg.id,
        'answer': result['answer'],
        'mode': result['mode'],
        'source': result['source'],
        'is_ai_generated': result['is_ai_generated'],
        'model': result['model'],
        'retrieved_kb_ids': result['retrieved_kb_ids'],
        'retrieved_kb_count': result['retrieved_kb_count'],
        'input_tokens': result['input_tokens'],
        'output_tokens': result['output_tokens'],
        'total_tokens': result['total_tokens'],
        'token_source': result['token_source'],
        'latency_ms': result['latency_ms'],
        'error': result['error'],
    })


@require_POST
def clear_chat_api_view(request):
    """Clear the current session's Brew Buddy chat history."""
    session_key = _get_session_key(request)
    deleted_count, _ = ChatMessage.objects.filter(session_key=session_key).delete()
    return JsonResponse({'ok': True, 'deleted': deleted_count})


@require_GET
def kb_view(request):
    """Display organized /kb knowledge-base entries with search and category filtering."""
    query = (request.GET.get('q') or '').strip()
    category = (request.GET.get('category') or '').strip()
    all_entries = load_kb_entries()
    categories = sorted({entry.get('category', 'general') for entry in all_entries})

    filtered = []
    q_lower = query.lower()
    for entry in all_entries:
        if category and entry.get('category') != category:
            continue
        if q_lower:
            haystack = ' '.join([
                entry.get('id', ''),
                entry.get('title', ''),
                entry.get('content', ''),
                ' '.join(entry.get('keywords', [])),
            ]).lower()
            if q_lower not in haystack:
                continue
        filtered.append(entry)

    return render(
        request,
        'assistant/kb.html',
        {
            'entries': filtered,
            'total_entries': len(all_entries),
            'categories': categories,
            'query': query,
            'category': category,
        },
    )


@require_GET
def eval_results_view(request):
    """
    Display saved Part B evaluation results from eval/results.json alongside
    live SQLite sales & order analytics.
    """
    results_path = Path(settings.BASE_DIR) / 'eval' / 'results.json'
    eval_data = None
    eval_error = ''
    paired_rows = []

    if results_path.exists():
        try:
            with open(results_path, 'r', encoding='utf-8') as handle:
                eval_data = json.load(handle)

            by_qid = {}
            for row in eval_data.get('results', []):
                qid = row.get('question_id')
                entry = by_qid.setdefault(qid, {'question_id': qid, 'question': row.get('question', '')})
                entry[row.get('mode')] = row
            paired_rows = [by_qid[qid] for qid in sorted(by_qid)]
        except (OSError, json.JSONDecodeError) as exc:
            eval_error = f'Unable to read eval/results.json: {exc}'

    return render(
        request,
        'assistant/eval_results.html',
        {
            'eval_data': eval_data,
            'paired_rows': paired_rows,
            'eval_error': eval_error,
            'results_exists': results_path.exists(),
            'metrics': get_dashboard_metrics(),
            'analytics': get_sales_and_order_analytics(),
        },
    )
