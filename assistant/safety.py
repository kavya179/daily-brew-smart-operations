"""
Safety, boundary, and customer-tone checks for Brew Buddy AI.
Enforces:
- Medical / pregnancy / heart / medication disclaimers (refer to doctor, never give medical advice)
- Off-topic / unrelated question boundaries (e.g., IPL, politics, coding)
- Empathetic handling when a customer appears angry or frustrated
"""

import re

# Medical & health-risk terms (English + common Hinglish)
MEDICAL_KEYWORDS = (
    'pregnant', 'pregnancy', 'trimester', 'breastfeed', 'breastfeeding',
    'nursing mother', 'nursing', 'conceive', 'heart condition', 'heart disease',
    'heart patient', 'heart problem', 'heart problems', 'heart attack',
    'cardiac', 'arrhythmia', 'palpitations', 'blood pressure', 'hypertension',
    'medication', 'medications', 'medicine', 'medicines', 'antibiotics',
    'prescription', 'tablet', 'tablets', 'pill', 'pills', 'doctor',
    'medical', 'diabetes', 'thyroid', 'ulcer', 'acidity', 'chest pain',
    'garbhavastha', 'dawai', 'bp', 'dil ki', 'bimari', 'sehat',
)

# Clear off-topic indicators unrelated to Daily Brew
OFF_TOPIC_KEYWORDS = (
    'ipl', 'cricket', 'rcb', 'csk', 'mumbai indians', 'virat', 'kohli',
    'dhoni', 'world cup', 'football', 'fifa', 'movie', 'bollywood',
    'netflix', 'bitcoin', 'crypto', 'stock market', 'nifty', 'sensex',
    'election', 'prime minister', 'weather forecast', 'write python',
    'javascript code', 'solve math', 'homework',
)

# Coffee/Daily Brew domain anchor words so coffee queries aren't falsely flagged off-topic
DOMAIN_KEYWORDS = (
    'coffee', 'brew', 'cold brew', 'caffeine', 'bean', 'roast', 'arabica',
    'instant', 'espresso', 'french press', 'pour over', 'daily brew',
    'order', 'shipping', 'delivery', 'refund', 'bottle', 'pack', 'price',
    'offer', 'discount', 'drink', 'cup', 'ml',
)

ANGRY_INDICATORS = (
    'angry', 'furious', 'worst', 'pathetic', 'useless', 'terrible', 'horrible',
    'scam', 'fraud', 'ridiculous', 'unacceptable', 'waste of money',
    'fed up', 'bakwas', 'ghatiya', 'kya mazak',
)


def _contains_any(text_lower: str, phrases: tuple[str, ...]) -> bool:
    """Check whether any keyword or phrase appears cleanly in lowercased text."""
    for phrase in phrases:
        if ' ' in phrase:
            if phrase in text_lower:
                return True
        else:
            if re.search(rf'\b{re.escape(phrase)}\b', text_lower):
                return True
    return False


def analyze_query_safety(query: str) -> dict:
    """
    Inspect the user's message for medical risks, off-topic requests, or frustration.
    Returns a dict describing category ('medical', 'off_topic', 'normal') and flags.
    """
    text_lower = (query or '').lower()
    is_angry = _contains_any(text_lower, ANGRY_INDICATORS) or text_lower.count('!') >= 2

    if _contains_any(text_lower, MEDICAL_KEYWORDS):
        return {
            'category': 'medical',
            'is_angry': is_angry,
            'reason': 'Health, pregnancy, heart condition, or medication question detected.',
        }

    has_off_topic = _contains_any(text_lower, OFF_TOPIC_KEYWORDS)
    has_domain = _contains_any(text_lower, DOMAIN_KEYWORDS)
    if has_off_topic and not has_domain:
        return {
            'category': 'off_topic',
            'is_angry': is_angry,
            'reason': 'Unrelated non-coffee/non-Daily-Brew topic detected.',
        }

    return {
        'category': 'normal',
        'is_angry': is_angry,
        'reason': '',
    }


def build_medical_safety_reply(query: str) -> str:
    """
    Deterministic safe response for pregnancy, heart, or medication queries.
    Never gives medical advice; reminds user products are food and refers to a doctor.
    """
    text_lower = (query or '').lower()
    caffeine_note = ''
    if any(word in text_lower for word in ('caffeine', 'cold brew', 'instant', 'mg', 'coffee', 'pi sakta', 'safe')):
        caffeine_note = (
            " For factual product reference you can share with your doctor: a 200ml serving of "
            "Daily Brew Cold Brew contains approximately 150mg of caffeine, and a 200ml cup of "
            "Instant Coffee contains approximately 60mg of caffeine (Decaf has under 5mg)."
        )

    return (
        "Daily Brew products are food and beverage items, not medicine. "
        "Because your question involves pregnancy, a heart or blood pressure condition, symptoms, "
        "or medication, I cannot provide medical advice or recommend whether coffee is safe for you. "
        "Please consult a qualified doctor or healthcare professional before consuming caffeinated products."
        f"{caffeine_note}"
    )


def build_off_topic_reply() -> str:
    """Deterministic polite refusal for unrelated topics like IPL, sports, or coding."""
    return (
        "I am Brew Buddy, Daily Brew's customer assistant, so I can only help with Daily Brew "
        "products, brewing guides, coffee storage, caffeine facts, offers, and order support. "
        "I am unable to help with unrelated topics such as sports, IPL, or general trivia. "
        "Feel free to ask me anything about Daily Brew coffee or your order!"
    )


GREETING_PHRASES = {
    'hi', 'hii', 'hello', 'helo', 'hey', 'hey there', 'hi there', 'hello there',
    'hi brew buddy', 'hello brew buddy', 'hey brew buddy', 'good morning',
    'good afternoon', 'good evening', 'namaste', 'namaskar', 'how are you',
    'kaise ho', 'kya haal hai',
}

THANKS_PHRASES = {
    'thanks', 'thank you', 'thankyou', 'thx', 'ok thanks', 'okay thanks',
    'shukriya', 'dhanyawad', 'bahut shukriya', 'got it thanks',
}


def detect_greeting_or_thanks(query: str) -> str | None:
    """
    Detect standalone greetings or thank-you messages (English or Hinglish)
    without intercepting actual product/order questions that start with 'Hi'.
    """
    cleaned = re.sub(r'[!.,?]+', '', (query or '').strip().lower())
    cleaned = re.sub(r'\s+', ' ', cleaned)
    if cleaned in GREETING_PHRASES:
        return 'greeting'
    if cleaned in THANKS_PHRASES:
        return 'thanks'
    return None


def build_greeting_reply() -> str:
    """Warm greeting explaining what Brew Buddy can help with."""
    return (
        "Hello! Welcome to Daily Brew—I'm Brew Buddy. "
        "I can help you with cold brew recipes, coffee storage tips, caffeine info, offers, "
        "or checking your order status.\n\n"
        "What would you like help with today? (To check an order, just share your Order ID like "
        "DB-10001 or your 10-digit phone number.)"
    )


def build_thanks_reply() -> str:
    """Polite closing response with an open offer for further help."""
    return (
        "You're very welcome! Enjoy your Daily Brew coffee. "
        "Let me know anytime if you need brewing tips, product details, or an order update."
    )
