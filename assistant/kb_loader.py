"""
Knowledge Base loader and keyword-based retrieval helpers for Brew Buddy AI.
Loads individual JSON entries from the /kb directory and provides both:
- Full KB formatting (used by baseline.py)
- Lightweight keyword retrieval returning top 2-3 entries (used by improved.py)
"""

import json
import re
from pathlib import Path

from django.conf import settings

# Default directory containing individual KB JSON files
KB_DIR = Path(settings.BASE_DIR) / 'kb'

# Lightweight Hinglish/domain synonym expansion to improve keyword recall
SYNONYM_MAP = {
    'kaise': ['how', 'recipe', 'make', 'brew'],
    'banaye': ['make', 'recipe', 'brew'],
    'banate': ['make', 'recipe', 'brew'],
    'rakh': ['store', 'storage', 'fridge', 'keep'],
    'rakhe': ['store', 'storage', 'fridge', 'keep'],
    'kitna': ['how much', 'caffeine', 'mg', 'price'],
    'kitne': ['days', 'how many', 'shipping', 'delivery'],
    'din': ['days', 'business days', 'weeks'],
    'kab': ['when', 'delivery', 'shipping'],
    'aayega': ['delivery', 'arrive', 'shipping'],
    'aaya': ['arrive', 'delivery', 'delay', 'late'],
    'nahi': ['not', 'delay', 'missing'],
    'dawai': ['medication', 'medicine', 'doctor'],
    'sehat': ['health', 'medical', 'doctor'],
    'dil': ['heart', 'cardiac'],
    'fridge': ['refrigerator', 'refrigerated', 'cold'],
    'paani': ['water'],
    'ghar': ['home'],
    'paise': ['refund', 'price'],
    'wapas': ['return', 'refund'],
    'toot': ['damaged', 'broken'],
    'leak': ['leaking', 'damaged', 'spilled'],
    'leaked': ['leaking', 'damaged', 'refund'],
    'ruined': ['damaged', 'refund', 'replacement'],
    'peene': ['drink', 'coffee'],
    'piye': ['drink', 'coffee'],
    'sakta': ['can'],
    'sakte': ['can'],
    'kahan': ['where', 'track', 'order'],
    'kidhar': ['where', 'track', 'order'],
    'bhejo': ['ship', 'delivery'],
    'bheja': ['shipped', 'delivery'],
    'mila': ['received', 'delivered'],
    'kharab': ['damaged', 'spoiled'],
    'paisa': ['refund', 'price'],
    'chhoot': ['discount', 'offer'],
    'sasta': ['offer', 'discount'],
    'kitni': ['how much', 'caffeine', 'mg'],
    'hoti': ['contains', 'is'],
    'batao': ['tell'],
    'samjhao': ['explain'],
}

STOP_WORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'can', 'do', 'for',
    'from', 'how', 'i', 'if', 'in', 'is', 'it', 'me', 'my', 'of', 'on', 'or',
    'our', 'please', 'should', 'so', 'tell', 'that', 'the', 'this', 'to',
    'use', 'what', 'when', 'where', 'which', 'who', 'will', 'with', 'you',
    'your', 'hai', 'ho', 'hota', 'kya', 'ke', 'ki', 'ko', 'main', 'mera',
    'meri', 'mujhe', 'pe', 'se', 'aur', 'abhi', 'tak', 'bhi', 'hoon',
}


def tokenize(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens, simple singular forms, and Hinglish synonyms."""
    raw_tokens = re.findall(r'[a-z0-9]+', (text or '').lower())
    expanded = []
    for token in raw_tokens:
        if token in STOP_WORDS:
            continue
        expanded.append(token)
        if len(token) > 4 and token.endswith('s') and not token.endswith('ss'):
            expanded.append(token[:-1])
        if token in SYNONYM_MAP:
            expanded.extend(SYNONYM_MAP[token])
    return expanded


def load_kb_entries(kb_dir: Path | None = None) -> list[dict]:
    """Load all JSON knowledge base entries sorted by filename."""
    target_dir = Path(kb_dir) if kb_dir else KB_DIR
    if not target_dir.exists():
        return []

    entries = []
    for file_path in sorted(target_dir.glob('*.json')):
        with open(file_path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
            data.setdefault('id', file_path.stem)
            entries.append(data)
    return entries


def format_kb_entries(entries: list[dict]) -> str:
    """Format a list of KB entries into plain text suitable for an LLM prompt."""
    if not entries:
        return 'No matching knowledge base entries found.'

    blocks = []
    for entry in entries:
        entry_id = entry.get('id', 'unknown')
        title = entry.get('title', 'Untitled')
        category = entry.get('category', 'general')
        content = entry.get('content', '')
        blocks.append(f"[{entry_id}] {title} ({category})\n{content}")
    return '\n\n'.join(blocks)


def score_entry(query_lower: str, query_tokens: set[str], entry: dict) -> float:
    """Compute a simple, explainable keyword relevance score for a single KB entry."""
    if not query_tokens:
        return 0.0

    score = 0.0
    keywords = [kw.lower() for kw in entry.get('keywords', [])]
    title_lower = entry.get('title', '').lower()
    content_lower = entry.get('content', '').lower()
    category_lower = entry.get('category', '').lower()

    # Exact multi-word or single whole-word/singularized keyword hits
    for kw in keywords:
        if ' ' in kw:
            if kw in query_lower:
                score += 4.0
        elif kw in query_tokens or re.search(rf'\b{re.escape(kw)}\b', query_lower):
            score += 2.5

    # Token overlap with title, category, and content
    title_tokens = set(re.findall(r'[a-z0-9]+', title_lower))
    content_tokens = set(re.findall(r'[a-z0-9]+', content_lower))

    for token in query_tokens:
        if token == category_lower:
            score += 2.0
        if token in title_tokens:
            score += 2.0
        if token in content_tokens:
            score += 1.0

    return score


def retrieve_relevant_kb(
    query: str,
    entries: list[dict] | None = None,
    top_k: int = 3,
    min_score: float = 3.5,
) -> list[dict]:
    """
    Select only the top_k (at most 3) most relevant KB entries using keyword matching
    and a relevance threshold. Prunes weak secondary entries when a strong top match
    exists so unrelated context is avoided.
    """
    all_entries = entries if entries is not None else load_kb_entries()
    safe_top_k = max(1, min(top_k, 3))
    query_lower = (query or '').lower()
    query_tokens = set(tokenize(query_lower))

    scored = []
    for entry in all_entries:
        score = score_entry(query_lower, query_tokens, entry)
        if score >= min_score:
            scored.append((score, entry))

    if not scored:
        return []

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top_score = scored[0][0]

    # Drop weak trailing matches when a clear primary topic matched strongly
    if top_score >= 8.0:
        cutoff = max(min_score, top_score * 0.55)
        scored = [(s, entry) for s, entry in scored if s >= cutoff]

    return [entry for _, entry in scored[:safe_top_k]]
