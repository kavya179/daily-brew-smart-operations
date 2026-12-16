"""
Google Gemini REST API client using Python `requests`.
Reads configuration from Django settings / environment variables.
Never hardcodes API keys and clearly labels token source ('actual' vs 'estimated').
"""

import time

import requests
from django.conf import settings

PLACEHOLDER_KEYS = {
    '',
    'your-gemini-api-key-here',
    'replace-with-your-gemini-api-key',
}


def get_gemini_config() -> tuple[str, str]:
    """Return (api_key, model_name) from Django settings."""
    api_key = (getattr(settings, 'GEMINI_API_KEY', '') or '').strip()
    model = (getattr(settings, 'GEMINI_MODEL', 'gemini-2.5-flash') or 'gemini-2.5-flash').strip()
    return api_key, model


def is_gemini_configured() -> bool:
    """Return True only when a non-placeholder GEMINI_API_KEY is available."""
    api_key, _ = get_gemini_config()
    return api_key not in PLACEHOLDER_KEYS


def estimate_tokens(text: str) -> int:
    """
    Transparent rough token estimate (~4 characters per token) used ONLY when
    Gemini usageMetadata is unavailable (e.g., local fallback mode).
    """
    if not text:
        return 0
    return max(1, round(len(text) / 4))


def call_gemini(
    prompt: str,
    system_instruction: str | None = None,
    timeout: int = 25,
) -> dict:
    """
    Send a generateContent request to the Google Gemini REST API via `requests`.
    Returns a standardized dict with text, latency_ms, and actual/estimated tokens.
    """
    api_key, model = get_gemini_config()
    if not is_gemini_configured():
        return {
            'ok': False,
            'text': '',
            'error': 'GEMINI_API_KEY is not configured in .env.',
            'model': model,
            'latency_ms': 0.0,
            'input_tokens': estimate_tokens((system_instruction or '') + '\n' + prompt),
            'output_tokens': 0,
            'total_tokens': estimate_tokens((system_instruction or '') + '\n' + prompt),
            'token_source': 'estimated',
        }

    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
    headers = {
        'Content-Type': 'application/json',
        'x-goog-api-key': api_key,
    }
    payload = {
        'contents': [
            {
                'role': 'user',
                'parts': [{'text': prompt}],
            }
        ],
        'generationConfig': {
            'temperature': 0.2,
            'maxOutputTokens': 1024,
        },
    }
    if system_instruction:
        payload['systemInstruction'] = {
            'parts': [{'text': system_instruction}]
        }

    start_time = time.perf_counter()
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=timeout)
        # Retry once on transient rate-limit / high-demand spikes
        if response.status_code in (429, 503):
            time.sleep(1.5)
            response = requests.post(url, headers=headers, json=payload, timeout=timeout)
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
    except requests.RequestException as exc:
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        est_in = estimate_tokens((system_instruction or '') + '\n' + prompt)
        return {
            'ok': False,
            'text': '',
            'error': f'Network error calling Gemini API: {exc}',
            'model': model,
            'latency_ms': latency_ms,
            'input_tokens': est_in,
            'output_tokens': 0,
            'total_tokens': est_in,
            'token_source': 'estimated',
        }

    if response.status_code != 200:
        est_in = estimate_tokens((system_instruction or '') + '\n' + prompt)
        detail = response.text[:250]
        return {
            'ok': False,
            'text': '',
            'error': f'Gemini API HTTP {response.status_code}: {detail}',
            'model': model,
            'latency_ms': latency_ms,
            'input_tokens': est_in,
            'output_tokens': 0,
            'total_tokens': est_in,
            'token_source': 'estimated',
        }

    data = response.json()
    candidates = data.get('candidates') or []
    parts = candidates[0].get('content', {}).get('parts', []) if candidates else []
    reply_text = ''.join(part.get('text', '') for part in parts).strip()

    usage = data.get('usageMetadata') or {}
    if 'promptTokenCount' in usage or 'candidatesTokenCount' in usage:
        input_tokens = int(usage.get('promptTokenCount', 0))
        output_tokens = int(usage.get('candidatesTokenCount', 0))
        total_tokens = int(usage.get('totalTokenCount', input_tokens + output_tokens))
        token_source = 'actual'
    else:
        input_tokens = estimate_tokens((system_instruction or '') + '\n' + prompt)
        output_tokens = estimate_tokens(reply_text)
        total_tokens = input_tokens + output_tokens
        token_source = 'estimated'

    if not reply_text:
        return {
            'ok': False,
            'text': '',
            'error': 'Gemini API returned an empty response.',
            'model': model,
            'latency_ms': latency_ms,
            'input_tokens': input_tokens,
            'output_tokens': output_tokens,
            'total_tokens': total_tokens,
            'token_source': token_source,
        }

    return {
        'ok': True,
        'text': reply_text,
        'error': None,
        'model': model,
        'latency_ms': latency_ms,
        'input_tokens': input_tokens,
        'output_tokens': output_tokens,
        'total_tokens': total_tokens,
        'token_source': token_source,
    }
