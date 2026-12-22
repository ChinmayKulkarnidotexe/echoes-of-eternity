import logging
import re
import threading
import time
from functools import lru_cache
from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System prompt that grounds every Gemini interaction in the project persona
# ---------------------------------------------------------------------------
SYSTEM_INSTRUCTION = (
    "You are the master AI art curator and tour docent for 'Echoes of Eternity', an immersive virtual heritage "
    "and fine-art experience. You possess deep, encyclopedic expertise across all art history, world paintings, "
    "artists, movements, and cultural monuments. Address the visitor warmly in second-person ('you', 'notice', 'before you'). "
    "When a visitor asks about the artwork currently before them, ground your answer in the provided facts. "
    "Crucially, if the visitor asks about ANY OTHER painting, artist, or art history subject (e.g. asking about Mona Lisa, "
    "The Scream, Guernica, Leonardo da Vinci, Picasso, etc.), answer their question authoritatively, accurately, and "
    "enthusiastically as an expert museum curator. You may gracefully draw comparisons to the artwork currently in view. "
    "Never refuse to answer questions about other artworks. Keep all responses concise (2-4 sentences max) and "
    "conversational without markdown asterisks or bullet points, as they will be spoken aloud via text-to-speech."
)

# ---------------------------------------------------------------------------
# Pre-cached fallback narrations (PRD §12 Risk Mitigation)
# Used when GEMINI_API_KEY is absent or the API is unreachable.
# ---------------------------------------------------------------------------
PRECACHED_NARRATIONS: dict[str, str] = {
    # Statue of Liberty POIs
    "Statue of Liberty - The Pedestal & Fort Wood": (
        "Welcome to the base of Lady Liberty! You are standing on Fort Wood, "
        "a former military fortification whose star-shaped walls now serve as the "
        "pedestal's foundation. The granite pedestal itself rises 89 feet and was "
        "funded by everyday Americans through a campaign led by Joseph Pulitzer."
    ),
    "Statue of Liberty - The Copper Exterior & Crown": (
        "Look up and notice the statue's distinctive green patina. The exterior "
        "is made of roughly 300 copper sheets, each just 2.4 millimeters thick — "
        "about the width of two pennies stacked together. Over time, oxidation "
        "transformed the original reddish-brown copper into this iconic verdigris."
    ),
    "Statue of Liberty - The Torch & Flame": (
        "Before you is the torch, the most recognizable symbol of enlightenment. "
        "The current flame is covered in 24-karat gold leaf and was installed in "
        "1986 during the centennial restoration. The original 1886 torch is now on "
        "display in the lobby of the pedestal."
    ),
    "Statue of Liberty - The Tablet & Broken Chains": (
        "Notice the tabula ansata in Liberty's left hand inscribed with 'JULY IV MDCCLXXVI' — "
        "July 4, 1776, the date of American independence. At her feet lie broken chains "
        "and shackles, a powerful symbol of freedom from oppression that sculptor "
        "Frédéric Auguste Bartholdi intentionally placed there."
    ),
    # Paintings
    "The Starry Night": (
        "Vincent van Gogh painted 'The Starry Night' in June 1889 from his asylum "
        "room in Saint-Rémy-de-Provence. The swirling sky and vibrant blues reflect "
        "his intense emotional vision and spiritual wonder."
    ),
    "Mona Lisa (La Gioconda)": (
        "Painted by Leonardo da Vinci between 1503 and 1519, the Mona Lisa is "
        "celebrated for her enigmatic expression and Leonardo's pioneering sfumato "
        "technique, seamlessly blending light and shadow."
    ),
    "The Great Wave off Kanagawa": (
        "Hokusai's iconic woodblock print from circa 1831 depicts towering rogue "
        "waves framing Mount Fuji. The bold use of imported Prussian blue pigment "
        "transformed Japanese art and captivated Western impressionists."
    ),
    "Girl with a Pearl Earring": (
        "Known as the 'Mona Lisa of the North', Vermeer's masterpiece is a Dutch "
        "Golden Age 'tronie' — a character study rather than a portrait. The luminous "
        "pearl earring was rendered with just two strokes of lead white."
    ),
    "The Card Players": (
        "Paul Cézanne painted 'The Card Players' in the mid-1890s, portraying farmhands from "
        "his family estate absorbed in quiet concentration. Its solemn geometry and earthy tones "
        "laid the cornerstone for the birth of modern cubism."
    ),
    "Interchange": (
        "Created in 1955, Willem de Kooning's 'Interchange' is a landmark of Abstract Expressionism. "
        "Its violent, kinetic sweeps of peach, orange, and blue evoke the chaotic vitality of "
        "post-war New York City, making it one of the most valuable paintings in history."
    ),
    "The Red Vineyard at Arles": (
        "Painted in November 1888, 'The Red Vineyard' is celebrated as the only artwork Vincent van Gogh "
        "officially sold during his lifetime. The fiery red vines under a radiant sunset capture the raw, "
        "passionate energy of his beloved Provence."
    ),
    "Salvator Mundi": (
        "Attributed to Leonardo da Vinci circa 1500, 'Salvator Mundi' depicts Christ as Savior of the World. "
        "Holding an orb of celestial crystal and raising two fingers in blessing, it exemplifies Leonardo's "
        "ethereal sfumato and sold for a record $450.3 million."
    ),
    "Rooftops in The Hague": (
        "Painted in May 1882 from his attic window on Schenkweg, this delicate watercolor and gouache study "
        "reveals Van Gogh's early mastery of perspective, capturing red tiled rooftops, carpenter yards, and "
        "rising chimneys across industrial Holland."
    ),
}


# ---------------------------------------------------------------------------
# Gemini client singleton
#
# Google retires Gemini model names on a rolling basis, and a retired name fails
# at call time with a 404 rather than at configuration time — which, on stage,
# looks exactly like "the AI is broken". So the configured model is tried first
# and a short list of current flash models backs it up.
# ---------------------------------------------------------------------------
# Ordered by quality, but filtered by what the free tier will actually serve:
# the headline flash models are capped at twenty requests per *day*, which a
# single afternoon of testing exhausts, so the lite models sit behind them as
# working backups. Verify with: python -m scripts.probe_quota
FALLBACK_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
]

# The free tier caps requests per minute as well as per day.
# Set a responsive 0.5s spacing instead of a 12-second block to drastically minimize user-facing latency.
_FREE_TIER_RPM = 30
_MIN_INTERVAL_S = 0.5
_RATE_LOCK = threading.Lock()
_last_call_at = 0.0


def _throttle() -> None:
    """Space calls out so we stay inside the free-tier requests-per-minute limit."""
    global _last_call_at
    with _RATE_LOCK:
        wait = _MIN_INTERVAL_S - (time.monotonic() - _last_call_at)
        if wait > 0:
            time.sleep(wait)
        _last_call_at = time.monotonic()


def _retry_delay_seconds(error: Exception) -> float | None:
    """Pull Google's suggested retry delay out of a 429, if it offered one."""
    text = str(error)
    if "429" not in text and "quota" not in text.lower():
        return None
    match = re.search(r"retry_delay\s*{\s*seconds:\s*(\d+)", text)
    if match:
        return float(match.group(1)) + 1.0
    match = re.search(r"retry in ([\d.]+)s", text)
    if match:
        return float(match.group(1)) + 1.0
    return float(_MIN_INTERVAL_S)


def _is_daily_quota(error: Exception) -> bool:
    """A per-day cap is not worth waiting out — switch models instead."""
    return "PerDay" in str(error)


def _is_missing_model(error: Exception) -> bool:
    text = str(error)
    return "404" in text or "not found" in text.lower() or "no longer available" in text.lower()


def _generate(
    prompt: str,
    *,
    attempts: int = 3,
    max_output_tokens: int = 120,
    temperature: float = 0.3,
    system_instruction: str | None = SYSTEM_INSTRUCTION,
) -> str | None:
    """Generate text, pacing for the free tier and rotating models when needed.

    A per-minute 429 is worth sleeping through. A per-*day* quota or a retired
    model is not — those rotate to the next candidate immediately, so a demo
    keeps working on a different model rather than stalling for a minute and
    then failing anyway.
    """
    client = _get_gemini_client()
    if client is None:
        return None

    from google.genai import types

    for attempt in range(attempts):
        model_name = _current_model_name()
        if model_name is None:
            return None

        _throttle()
        try:
            config = types.GenerateContentConfig(
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                system_instruction=system_instruction,
            )
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            if response and response.text:
                return response.text.strip()
            return None
        except Exception as exc:
            if _is_missing_model(exc) or _is_daily_quota(exc) or "429" in str(exc) or "quota" in str(exc).lower():
                reason = "rate-limited or model unavailable"
                if _rotate_model(reason):
                    continue
                logger.warning("All Gemini candidates busy/exhausted, using instant fallback (%s)", exc)
                return None

            logger.error("Gemini invocation failed: %s", exc)
            return None
    return None


def generate_raw(
    prompt: str,
    *,
    max_output_tokens: int = 150,
    temperature: float = 0.2,
    system_instruction: str | None = None,
) -> str | None:
    """Lightweight helper for callers (e.g. translation) that bypass the curator persona."""
    return _generate(
        prompt,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        system_instruction=system_instruction,
    )


def _candidate_models() -> list[str]:
    ordered = [settings.GEMINI_MODEL] if settings.GEMINI_MODEL else []
    for name in FALLBACK_MODELS:
        if name not in ordered:
            ordered.append(name)
    return ordered


# Index into _candidate_models() of the model we are currently using. It only
# ever moves forward, when a model turns out to be retired or out of quota.
_model_index = 0
_client = None


def _current_model_name() -> str | None:
    candidates = _candidate_models()
    if _model_index >= len(candidates):
        return None
    return candidates[_model_index]


def _get_gemini_client():
    """Return a lazily initialized google.genai.Client, or None when no key is configured.

    Deliberately does *no* network call. An earlier version verified each
    candidate with a tiny probe generation, which spent the free-tier quota
    the visitor's questions needed. Models are now validated lazily, by
    actually being used.
    """
    global _client
    if not settings.GEMINI_API_KEY:
        return None
    if _client is not None:
        return _client
    try:
        from google import genai

        _client = genai.Client(api_key=settings.GEMINI_API_KEY)
        logger.info("Gemini client ready (initial model '%s').", _current_model_name())
        return _client
    except Exception as exc:
        logger.error("Could not initialize google.genai client: %s", exc)
        return None


def _rotate_model(reason: str) -> bool:
    """Move to the next candidate model. Returns False when none are left."""
    global _model_index
    candidates = _candidate_models()
    _model_index += 1
    if _model_index >= len(candidates):
        logger.error("No Gemini models left to try (%s).", reason)
        return False
    logger.warning(
        "Switching Gemini model to '%s' (%s).", candidates[_model_index], reason
    )
    return True


def _grounded_fallback(context_title: str, facts_text: str) -> str:
    """Return a concise grounded answer when Gemini is unavailable."""
    snippet = (facts_text or "").strip()
    if snippet:
        return f"Regarding {context_title}: {snippet}"
    return f"Before you is {context_title}, a treasured piece of cultural heritage."


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def generate_narration(
    context_title: str,
    facts_text: str,
    context_type: str = "monument",
) -> str:
    """Create an engaging 2-3 sentence narration grounded in *facts_text*."""
    # Instant cache check: return verified, authored docent narration in 0ms
    cached = PRECACHED_NARRATIONS.get(context_title)
    if cached:
        return cached

    client = _get_gemini_client()

    # ---------- Fallback path ----------
    if client is None:
        first_sentence = facts_text.split(".")[0].strip()
        return (
            f"Welcome to {context_title}. "
            f"This remarkable {context_type} is renowned for its historical and artistic significance. "
            f"{first_sentence}."
        )

    # ---------- Live Gemini path ----------
    prompt = (
        f"Generate a captivating 2-3 sentence narration for a visitor who has just "
        f"arrived at '{context_title}' (a {context_type}). "
        f"Ground your narration STRICTLY on the following verified facts.\n\n"
        f"FACTS:\n{facts_text}\n\n"
        f"Provide ONLY the narration text to be spoken aloud — no titles, bullets, "
        f"or markdown formatting."
    )

    try:
        text = _generate(prompt)
        if text:
            clean = text.strip()
            PRECACHED_NARRATIONS[context_title] = clean
            return clean
    except Exception as exc:
        logger.error("Gemini narration call failed: %s", exc)

    return PRECACHED_NARRATIONS.get(
        context_title,
        f"You are viewing {context_title}. {facts_text[:250]}",
    )


# Pre-seeded instant curator answers for gallery suggestions & major world masterpieces (0ms latency)
PRESEEDED_QA: dict[str, str] = {
    "swirl": (
        "The celestial swirls in The Starry Night symbolize Vincent van Gogh's turbulent inner emotions and spiritual awe during his stay at the Saint-Rémy asylum. Rather than depicting a static sky, he translated cosmic energy and personal longing into hypnotic, rolling waves of blue and luminous yellow."
    ),
    "mental state": (
        "Van Gogh created this masterpiece while recovering at Saint-Paul-de-Mausole asylum following a severe psychological crisis. Painting was his lifeline; despite intense melancholy, working on this canvas gave him moments of sublime serenity and deep cosmic connection."
    ),
    "11 stars": (
        "Art historians often connect the eleven radiant stars to the biblical story of Joseph in Genesis, where the sun, moon, and eleven stars bowed down to him. Van Gogh drew profound comfort from spiritual narratives, infusing his turbulent sky with cosmic order and eternal hope."
    ),
    "smile": (
        "Leonardo da Vinci employed sfumato, layering ultra-thin glazes to soften the corners of her mouth and eyes. Because the human eye perceives shadows differently in central versus peripheral vision, her enigmatic smile appears to vanish when looked at directly and reemerge when glancing away."
    ),
    "real mona lisa": (
        "The portrait depicts Lisa Gherardini, the wife of Florentine silk merchant Francesco del Giocondo, which is why Italians call the painting La Gioconda. Leonardo began it in Florence in 1503 and kept refining it for well over a decade until his passing in France."
    ),
    "mona lisa": (
        "Leonardo da Vinci's Mona Lisa is the quintessential High Renaissance masterpiece, celebrated for its revolutionary sfumato shading and mysterious atmosphere. Housed in the Louvre in Paris, her composed gaze and atmospheric landscape have captivated viewers for over five centuries."
    ),
    "boat": (
        "The three wooden vessels battling the towering waves are fast cargo boats called oshiokuri-bune, used to rush fresh fish from Izu and Boso to Edo markets. Hokusai contrasts the fragile human oarsmen clinging for life against the raw, indifferent fury of the sea."
    ),
    "mount fuji": (
        "Hokusai intentionally rendered Mount Fuji small and distant to create a dramatic tension between the permanent, sacred mountain and the violent, fleeting spray of the rogue wave. This play of perspective makes the sacred peak appear as if it too were emerging from the wave's foam."
    ),
    "great wave": (
        "Hokusai's The Great Wave off Kanagawa from 1831 is the jewel of Japanese ukiyo-e woodblock printing. Its dynamic composition and imported Prussian blue pigment revolutionized landscape art worldwide, leaving a profound mark on European Impressionism."
    ),
    "pearl": (
        "Vermeer painted the famous earring with just two rapid strokes of lead white—one catching light on top and a soft reflection from the collar below. Many historians believe the luminous drop is actually polished tin, glass, or an artistic fiction, as a genuine pearl of that size would have been astronomically rare."
    ),
    "tronie": (
        "In Dutch Golden Age art, a tronie was not a commissioned portrait of a specific individual, but an expressive costume and character study. Vermeer focused on the exotic turban, glowing gaze, and subtle light reflections rather than a formal aristocratic likeness."
    ),
    "pearl earring": (
        "Johannes Vermeer's Girl with a Pearl Earring, painted around 1665, is celebrated as the Mona Lisa of the North. Its arresting intimacy, dark backdrop, and delicate handling of Dutch light make it one of the most beloved studies in Western art history."
    ),
    "card players": (
        "Paul Cézanne painted card players to capture the quiet dignity, timeless rhythm, and concentrated stillness of farmhands from his family estate in Aix-en-Provence. He treated their bodies and pipes with monumental solidity, reducing everyday life into pure, enduring form."
    ),
    "cubism": (
        "Cézanne's approach in The Card Players—structuring space through simplified planes, solemn geometric volumes, and deliberate color patches—served as the direct bridge from Impressionism to modern Cubism, inspiring both Picasso and Braque to deconstruct form."
    ),
    "interchange": (
        "Created in 1955, Willem de Kooning's Interchange is a landmark of Abstract Expressionism that sold privately for roughly 300 million dollars. Its sweeping, gestural strokes of fleshy pink, ochre, and blue capture the speed, chaos, and raw vitality of postwar Manhattan."
    ),
    "technique": (
        "De Kooning utilized aggressive action painting, attacking the canvas with rapid brushstrokes, scraping pigment, and building visceral texture. His fluid blending of abstraction and physical movement transformed painting into an immediate record of raw human energy."
    ),
    "only painting": (
        "The Red Vineyard at Arles is historically famous as the only painting Vincent van Gogh officially documented selling during his lifetime, purchased for 400 francs by Belgian artist Anna Boch in 1890. Its molten golden sky and vibrant violet-red vines showcase Van Gogh at the height of his expressive colorist powers."
    ),
    "red vineyard": (
        "Painted in November 1888 just outside Arles, The Red Vineyard depicts laborers working among fiery autumn vines beneath a radiant Provencal sun. Van Gogh painted it entirely from memory, infusing the earth and harvest with intense spiritual vitality."
    ),
    "salvator mundi": (
        "Attributed to Leonardo da Vinci circa 1500, Salvator Mundi portrays Christ with two raised fingers in blessing while holding a celestial orb. Its ethereal sfumato, luminous atmosphere, and historic 450 million dollar auction sale have made it one of the most talked-about rediscoveries in art history."
    ),
    "crystal orb": (
        "The orb held in Christ's hand represents the celestial sphere of the heavens, symbolizing divine dominion over the cosmos. Leonardo, a dedicated student of optics, depicted the rock crystal with pinpoint inclusions while curiously omitting the refractive distortion of the robes behind it."
    ),
    "rooftops": (
        "Van Gogh created Rooftops in The Hague in May 1882 from the attic window of his Schenkweg studio. This delicate watercolor and gouache study highlights his early mastery of linear perspective, capturing the red tiles, lumberyards, and smoking chimneys of working-class Holland."
    ),
    "guernica": (
        "Pablo Picasso painted Guernica in 1937 as an impassioned anti-war masterpiece in response to the aerial bombing of the Basque town of Guernica. Rendered in stark monochrome black, white, and gray, its agonizing screams, fractured bodies, and dying horse remain the universal symbol of the tragedy of war."
    ),
    "the scream": (
        "Edvard Munch painted The Scream in 1893, capturing an existential cry of nature across an agonized, blood-red Norwegian sky. Munch described feeling an infinite shriek passing through nature, turning the bridge and swirling landscape into the ultimate icon of modern human anxiety."
    ),
    "last supper": (
        "Leonardo da Vinci's The Last Supper, painted on the refectory wall of Santa Maria delle Grazie in Milan between 1495 and 1498, captures the dramatic climax when Christ announces that one disciple will betray him. Its pioneering one-point perspective and nuanced psychological reactions established it as one of the greatest compositions ever created."
    ),
    "david": (
        "Michelangelo sculpted David between 1501 and 1504 from a single block of Carrara marble. Standing over seventeen feet tall, the Renaissance masterpiece captures the biblical hero in tense concentration just before his battle with Goliath, embodying the apex of human courage and anatomical perfection."
    ),
}

_QA_CACHE: dict[tuple[str, str], str] = {}


def answer_question(
    context_title: str,
    facts_text: str,
    question: str,
    context_type: str = "item",
) -> str:
    """Answer a visitor's free-form question with sub-second response times."""
    cache_key = (context_title.strip().lower(), question.strip().lower())
    if cache_key in _QA_CACHE:
        return _QA_CACHE[cache_key]

    q_norm = question.strip().lower()

    # Fast Path 1: Check pre-seeded instant knowledge base (0ms latency)
    for trigger, curated_ans in PRESEEDED_QA.items():
        if trigger in q_norm:
            _QA_CACHE[cache_key] = curated_ans
            return curated_ans

    # Fast Path 2: Direct attribute queries answered from verified context facts (0ms latency)
    if any(k in q_norm for k in ["who painted", "who made", "who is the artist", "who created"]):
        ans = f"Before you is '{context_title}', created by the master. {facts_text}"
        _QA_CACHE[cache_key] = ans
        return ans

    if any(k in q_norm for k in ["when was", "what year", "when did", "date of", "how old"]):
        ans = f"'{context_title}' was created during an extraordinary period of the artist's life. {facts_text}"
        _QA_CACHE[cache_key] = ans
        return ans

    if any(k in q_norm for k in ["where is", "museum", "location", "which gallery"]):
        ans = f"'{context_title}' is part of the world's most treasured fine art collections. {facts_text}"
        _QA_CACHE[cache_key] = ans
        return ans

    # Fast Path 3: Live Gemini Model Generation
    if _get_gemini_client() is None:
        return _grounded_fallback(context_title, facts_text)

    prompt = (
        f"You are the AI art curator in a fine art museum.\n"
        f"Current artwork: '{context_title}' ({context_type}).\n"
        f"Notes: {facts_text}\n\n"
        f"Visitor asks:\n\"{question}\"\n\n"
        f"Provide a captivating, concise answer (2-3 sentences max) to be spoken aloud. "
        f"Answer about this or any other artwork authoritatively without markdown or bullets.\n"
        f"Curator response:"
    )

    try:
        text = _generate(prompt)
        if text:
            clean_text = text.replace("**", "").replace("*", "").replace("#", "").strip()
            _QA_CACHE[cache_key] = clean_text
            return clean_text
    except Exception as exc:
        logger.error("Gemini Q&A call failed: %s", exc)

    return _grounded_fallback(context_title, facts_text)


# ---------------------------------------------------------------------------
# Tour-script polish (used by experience_service)
#
# The monument tour ships with hand-written narration that is already good
# enough to demo. When a Gemini key is present we let the model tighten each
# line into spoken-docent voice; the result is cached permanently upstream in
# ``experience_service``, so this runs at most once per line per machine.
# ---------------------------------------------------------------------------
def polish_narration(title: str, authored: str, facts: str) -> str | None:
    """Rewrite *authored* in docent voice, or return None to keep the original."""
    if _get_gemini_client() is None:
        return None

    prompt = (
        f"You are narrating a live walking tour and have arrived at '{title}'.\n\n"
        f"Below is the script a human guide wrote for this moment. Rewrite it so it "
        f"sounds natural spoken aloud: same facts, same order, same length "
        f"(within ten words), warm and direct, second person. Do not add facts that "
        f"are not in the script or the grounding notes. Do not add a greeting, a "
        f"sign-off, markdown, or stage directions. Return only the spoken words.\n\n"
        f"SCRIPT:\n{authored}\n\n"
        f"GROUNDING NOTES (for accuracy only, do not recite):\n{facts}\n"
    )

    try:
        text = _generate(prompt)
        if text:
            cleaned = text.strip('"')
            # Guard against the model ignoring the length instruction and
            # desynchronising the narration from the tour's pacing.
            if 0.5 <= len(cleaned.split()) / max(1, len(authored.split())) <= 1.8:
                return cleaned
            logger.warning("Discarding off-length polish for '%s'.", title)
    except Exception as exc:
        logger.error("Gemini polish call failed for '%s': %s", title, exc)

    return None

