"""Prompt craft: what a good prompt for each kind of task contains, and how to measure whether a prompt has it.

Three parts, all deterministic, offline and free of any model call:

1. ``detect_slots``  reads what the user ALREADY said (audience, tone, length, format, style, camera, duration, genre, input material, error text ...).
2. ``BLUEPRINTS``    per task family: the role, the method, the output format, the self-check and the rule for missing information that a strong prompt of that
                     kind carries, plus which details only the USER can supply (``NEEDS``).
3. ``assess``        a rubric applied identically to the original and the optimized text, so "before -> after" is measured, not asserted.

Honesty rules, enforced by tests: the library never writes a digit (so it cannot invent a figure), never states a fact about the subject, and every sentence it adds
is an instruction about HOW to answer. Anything about WHAT to answer (audience, facts, numbers, style choices) stays the user's: when it is missing it is reported
as a missing detail with a fill-in line, never made up.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# ── 1. slot detection ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

_AUDIENCES = (
    "beginners?", "novices?", "kids?", "children", "teenagers?", "students?", "high[- ]school(?:ers)?", "undergraduates?", "experts?", "professionals?", "executives?", "managers?",
    "investors?", "customers?", "clients?", "developers?", "engineers?", "designers?", "marketers?", "recruiters?", "stakeholders?", "the board", "a general audience",
    "non[- ]technical (?:readers?|people|users?|audience)", "technical (?:readers?|audience)", "the public", "my (?:boss|team|manager|class|teacher|professor)",
    "a (?:five|5)[- ]year[- ]old", "seniors?", "parents?", "patients?", "users?", "employees?", "readers?", "subscribers?", "visitors?",
)
_AUDIENCE_RX = re.compile(r"\b(?:for|to|aimed at|targeting|targeted at|geared (?:to|towards?)|suitable for|understandable (?:by|to))\s+(?:an?\s+|the\s+)?((?:" + "|".join(_AUDIENCES) + r")(?:\s+\w+){0,2}?)\b(?=[\s.,;:!?)]|$)", re.I)
_AUDIENCE_LABEL_RX = re.compile(r"\baudience\s*[:\-]\s*([^\n.]{2,60})", re.I)
_TONES = ("formal", "informal", "casual", "friendly", "professional", "humorous", "funny", "witty", "playful", "serious", "persuasive", "academic", "warm", "neutral", "inspirational",
          "empathetic", "authoritative", "conversational", "concise", "detailed", "technical", "simple", "poetic", "dramatic", "sarcastic", "optimistic", "urgent", "polite", "bold", "calm")
_TONE_RX = re.compile(r"\b(" + "|".join(_TONES) + r")\b(?:\s+(?:and|but|yet)\s+(" + "|".join(_TONES) + r")\b)?", re.I)
_TONE_LABEL_RX = re.compile(r"\b(?:tone|voice|style of writing)\s*[:\-]\s*([^\n.]{2,40})", re.I)
_UNIT = r"(?:words?|sentences?|paragraphs?|bullets?|bullet points?|points?|slides?|pages?|lines?|characters?|chars|items?|steps?|examples?|options?|ideas?|names?|titles?|questions?|sections?|chapters?|rows?|columns?|tweets?|stanzas?|verses?|seconds?|secs?|minutes?|mins?|hours?|bars?|scenes?|shots?)"
_LENGTH_RX = re.compile(r"\b(?:(?:under|below|within|at most|at least|about|around|max(?:imum)?|min(?:imum)?|no more than|up to|exactly|roughly|approximately|less than|more than)\s+)?\d+(?:\s*[-–]\s*\d+)?\s*(?:" + _UNIT + r")\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|a few|several)\s+(?:" + _UNIT + r")\b", re.I)
_BRIEF_RX = re.compile(r"\b(?:short|brief(?:ly)?|concise(?:ly)?|one[- ]liner|tl;?dr|in a nutshell|long[- ]form|in[- ]depth|comprehensive|detailed|thorough|one sentence|one paragraph|a single sentence)\b", re.I)
_FORMATS = (
    r"json", r"csv", r"yaml", r"xml", r"html", r"markdown", r"a table", r"table", r"bullet(?:ed)? (?:list|points?)", r"bullets", r"numbered list", r"checklist", r"outline", r"an? email", r"essay",
    r"a? ?code block", r"step[- ]by[- ]step", r"pseudocode", r"a? ?diagram", r"a? ?memo", r"a? ?report", r"a? ?script", r"plain text", r"sql", r"a? ?summary", r"tl;?dr", r"a? ?pros and cons list",
    r"a? ?comparison table", r"flow ?chart", r"mind ?map", r"q&a", r"faq", r"a? ?cheat ?sheet", r"a? ?timeline",
)
_FORMAT_RX = re.compile(r"\b(?:as|in|into|using|with|return|output|format(?:ted)?(?: as)?|give (?:me )?(?:it )?(?:as|in))\s+(?:an? |the )?(" + "|".join(_FORMATS) + r")\b|\b(json|csv|yaml|markdown|bullet points?|bullets|numbered list|checklist|outline|pseudocode|plain text|table|step[- ]by[- ]step)\b", re.I)
_FORMAT_LABEL_RX = re.compile(r"\b(?:output|format|respond|return|response)(?: format)?\s*[:\-]\s*([^\n]{2,80})", re.I)
_LANG_RX = re.compile(r"\b(?:in|into|to|from)\s+(english|spanish|french|german|italian|portuguese|dutch|russian|chinese|mandarin|cantonese|japanese|korean|arabic|hindi|bengali|urdu|turkish|polish|swedish|greek|hebrew|thai|vietnamese|indonesian|ukrainian|latin)\b", re.I)
_STYLES = (
    "cinematic", "photorealistic", "photo[- ]?realistic", "realistic", "hyper[- ]?realistic", "anime", "manga", "cartoon", "comic(?: book)?", "watercolou?r", "oil painting", "acrylic", "sketch",
    "pencil drawing", "charcoal", "line art", "pixel art", "voxel", "low[- ]poly", "3d render(?:ed)?", "3d", "isometric", "flat design", "minimali(?:st|stic)", "vintage", "retro", "cyberpunk", "steampunk",
    "synthwave", "vaporwave", "noir", "gothic", "surreal", "abstract", "impressionist", "art deco", "pop art", "studio ghibli", "pixar[- ]style", "claymation", "stop[- ]motion", "documentary",
    "film grain", "vhs", "black and white", "monochrome", "pastel", "neon", "moody", "dreamy", "epic", "whimsical", "futuristic", "fantasy", "sci[- ]?fi", "baroque", "ukiyo-?e", "concept art", "matte painting",
    "golden hour", "studio lighting", "soft lighting", "dramatic lighting", "volumetric light(?:ing)?", "backlit", "rim light(?:ing)?", "bokeh", "macro", "long exposure", "tilt[- ]shift",
)
_STYLE_RX = re.compile(r"\b(" + "|".join(_STYLES) + r")\b", re.I)
_CAMERA_RX = re.compile(r"\b(close[- ]up|extreme close[- ]up|wide (?:shot|angle)|establishing shot|medium shot|aerial|drone (?:shot|footage|view)|tracking shot|dolly(?: in| out| zoom)?|pan(?:ning)?|tilt(?:ing)?|zoom(?:ing)? (?:in|out)|slow[- ]motion|slow[- ]mo|time[- ]?lapse|hyperlapse|first[- ]person|pov|handheld|steadicam|crane shot|over[- ]the[- ]shoulder|low angle|high angle|bird'?s[- ]eye|dutch angle|static shot|orbit(?:ing)?|fpv)\b", re.I)
_ASPECT_RX = re.compile(r"\b(\d{1,2}\s*:\s*\d{1,2}|portrait|landscape|square|vertical|widescreen|ultra[- ]?wide|(?:\d{3,4}\s*[x×]\s*\d{3,4})|4k|8k|hd|1080p|720p)\b", re.I)
_DURATION_RX = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:-|–|to)?\s*\d*\s*(?:seconds?|secs?|s|minutes?|mins?|hours?))\b|\b(?:short|long)\s+(?:clip|loop|video|track|song)\b", re.I)
_GENRES = ("pop", "rock", "jazz", "blues", "country", "folk", "hip[- ]?hop", "rap", "r&b", "soul", "funk", "disco", "house", "techno", "trance", "edm", "dubstep", "drum and bass", "lo-?fi", "ambient",
           "classical", "orchestral", "cinematic", "metal", "punk", "indie", "reggae", "latin", "bossa nova", "k-?pop", "j-?pop", "gospel", "synth-?pop", "trap", "afrobeats", "chillhop", "acoustic", "instrumental", "a cappella", "choir")
_GENRE_RX = re.compile(r"\b(" + "|".join(_GENRES) + r")\b", re.I)
_MOOD_RX = re.compile(r"\b(upbeat|energetic|calm|relaxing|melancholic|sad|happy|joyful|uplifting|dark|haunting|romantic|tense|suspenseful|triumphant|nostalgic|dreamy|aggressive|peaceful|mysterious|epic|playful|sombre|somber|hopeful|angry|cozy|chill|soothing|intense|warm|bright|gloomy|eerie)\b", re.I)
_TEMPO_RX = re.compile(r"\b(\d{2,3}\s*bpm|slow tempo|fast tempo|mid[- ]tempo|up[- ]tempo|slow|fast|mid-tempo)\b", re.I)
_VOICE_RX = re.compile(r"\b(male|female|deep|soft|raspy|warm|bright|young|old|elderly|british|american|australian|indian|irish|scottish|southern|robotic|whisper(?:ing)?|narrator|announcer|child(?:like)?|gravelly|smooth|cheerful)\b(?:\s+voice)?", re.I)
_ERROR_RX = re.compile(r"(?:traceback \(most recent|\b\w*(?:Error|Exception)\b\s*[:(]|\bSegmentation fault\b|\bpanic:|\bstack ?trace\b|\bcannot read propert|\bis not defined\b|\bundefined is not|\bnull ?pointer|\bexit code\b|\bHTTP (?:4|5)\d\d\b|\b(?:4|5)\d\d (?:error|status)\b|\bfailed with\b|\bthrows?\b|\bcrash(?:es|ed)?\b)", re.I)
_EXPECT_RX = re.compile(r"\b(should|expected|expect|supposed to|instead of|but (?:it|i) (?:get|got|see|saw)|want(?:ed)? it to|returns? [^\n.]{2,30} instead)\b", re.I)
_URL_RX = re.compile(r"https?://\S+")
_FENCE_RX = re.compile(r"```")
_HEADING_RX = re.compile(r"(?m)^\s*(task|prompt|context|input|background|requirements?|constraints?|instructions?|output(?: format)?(?: \([^)\n]*\))?|format|role|audience|examples?|steps?|goal|objective|details?(?: stated[^:\n]*| given)?|style|tone|data|code|error|expected|actual|notes?|how to respond|direction|deliverable|if information is missing|where details are left open|before you finish[^:\n]*|suggested structure)\s*:", re.I)
_ACTION_VERBS = frozenset(
    "write draft compose create generate make build develop design implement code fix debug explain describe summarize summarise list outline compare contrast analyze analyse evaluate review "
    "translate convert rewrite rephrase edit proofread improve refactor optimize optimise suggest recommend plan schedule brainstorm propose give provide show tell find identify extract classify "
    "categorize categorise calculate compute solve derive prove estimate predict forecast research investigate draw paint render illustrate animate produce sketch prepare format check test "
    "simplify expand shorten condense critique rank sort filter parse clean transform migrate deploy configure set install add remove update teach help answer name title define".split())
_STOP = frozenset("a an the of to in on for and or but with without by at from as is are was were be been being this that these those it its my your our their i me we you he she they them his her what which who whom "
                  "how why when where do does did can could should would will shall may might must please just really very some any all each every more most also so than then there here about into over under".split())


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" \t\n.,;:-")


def _first(rx: "re.Pattern[str]", text: str, group: int = 1) -> Optional[str]:
    m = rx.search(text)
    if not m:
        return None
    for g in ([group] + list(range(1, (m.re.groups or 0) + 1))):
        v = m.group(g) if g <= (m.re.groups or 0) else m.group(0)
        if v:
            return _clean(v)
    return _clean(m.group(0))


def detect_slots(text: str, entities: Optional[List[Dict[str, str]]] = None) -> Dict[str, str]:
    """What the prompt already states, as short verbatim-ish values. Keys: audience, tone, length, format, language_out, style, camera, aspect, duration, genre, mood, tempo, voice,
    programming_language, framework, input (fence|quote|pasted|url), error, expected."""
    slots: Dict[str, str] = {}
    body = re.sub(r"```.*?```", " ", text, flags=re.S)          # prose only: a code block's words are not the user's instructions
    a = _first(_AUDIENCE_LABEL_RX, body) or _first(_AUDIENCE_RX, body)
    if a:
        slots["audience"] = a
    t = _first(_TONE_LABEL_RX, body)
    if not t:
        m = _TONE_RX.search(body)
        if m:
            t = _clean(" and ".join(g for g in m.groups() if g))
    if t:
        slots["tone"] = t
    ln = _LENGTH_RX.search(body)
    if ln:
        slots["length"] = _clean(ln.group(0))
    else:
        b = _BRIEF_RX.search(body)
        if b:
            slots["length"] = _clean(b.group(0))
    f = _first(_FORMAT_LABEL_RX, body)
    if not f:
        m = _FORMAT_RX.search(body)
        if m:
            f = _clean(next(g for g in m.groups() if g))
    if f:
        slots["format"] = f
    lg = _first(_LANG_RX, body)
    if lg:
        slots["language_out"] = lg
    styles = []
    for m in _STYLE_RX.finditer(body):
        v = _clean(m.group(1)).lower()
        if v not in styles:
            styles.append(v)
    if styles:
        slots["style"] = ", ".join(styles[:4])
    for key, rx in (("camera", _CAMERA_RX), ("aspect", _ASPECT_RX), ("duration", _DURATION_RX), ("genre", _GENRE_RX), ("mood", _MOOD_RX), ("tempo", _TEMPO_RX), ("voice", _VOICE_RX)):
        found: List[str] = []
        for m in rx.finditer(body):                       # keep every distinct mention ("slow motion", "drone shot"), not just the first
            v = _clean(next((g for g in m.groups() if g), m.group(0))).lower()
            if v and v not in found:
                found.append(v)
        if found:
            slots[key] = ", ".join(found[:3])
    for e in entities or []:
        if e.get("type") in ("programming_language", "framework") and e["type"] not in slots:
            slots[e["type"]] = e["value"]
    if _FENCE_RX.search(text):
        slots["input"] = "code block"
    elif re.search(r"(?m)^[ \t]*>", text):
        slots["input"] = "quoted block"
    elif _URL_RX.search(text):
        slots["input"] = "link"
    elif re.search(r"[:\n]\s*[\"“][^\"”]{20,}[\"”]", text) or (len(text.split()) >= 60 and re.search(r"\b(?:below|following|attached|this (?:text|article|email|essay|paragraph|data|document|code|passage)|here(?:'s| is| are))\b", text, re.I)):
        slots["input"] = "pasted material"
    elif len(text.split()) >= 90:
        slots["input"] = "pasted material"
    if _ERROR_RX.search(text):
        slots["error"] = "error or failure described"
    if _EXPECT_RX.search(body):
        slots["expected"] = "expected behaviour described"
    return slots


# ── 2. blueprints ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Need:
    """A detail only the user can provide. ``slot`` is the detect_slots key (or a tuple of keys, any of which satisfies it)."""
    key: str
    label: str
    why: str
    template: str
    slots: Tuple[str, ...]
    weight: float = 1.0


@dataclass(frozen=True)
class Blueprint:
    label: str
    role: str
    method: Tuple[str, ...]
    output: str
    checks: Tuple[str, ...]
    unknowns: str
    structure: str = ""
    needs: Tuple[Need, ...] = ()
    needs_input: bool = False        # the task works on material the user must supply (text to edit, code to fix, data to analyse)
    medium: bool = False             # a brief for a generation tool rather than a question to a chat model


_N_AUD = Need("audience", "Audience", "Who reads or uses it decides the vocabulary, depth and tone.", "Audience: ", ("audience",), 1.2)
_N_TONE = Need("tone", "Tone", "Tone is the most common reason a draft needs a rewrite.", "Tone: ", ("tone",), 0.8)
_N_LEN = Need("length", "Length", "Without a length the answer is either too thin or too long.", "Length: ", ("length",), 1.0)
_N_FMT = Need("format", "Output format", "Naming the format (list, table, JSON, email ...) removes a round of reformatting.", "Output format: ", ("format",), 1.0)
_N_LANG = Need("language", "Language / framework", "Code differs by language and version; a wrong guess wastes the answer.", "Language and version: ", ("programming_language", "framework"), 1.4)
_N_IO = Need("example", "Example input and expected output", "A worked example is the clearest statement of what 'correct' means.", "Example input and expected output: ", ("expected",), 1.0)
_N_CONS = Need("constraints", "Constraints", "Performance, libraries, style rules or things to avoid.", "Constraints (performance, libraries, style, things to avoid): ", ("length", "format"), 0.6)
_N_PURPOSE = Need("purpose", "Goal", "Saying what the result is for lets the answer be shaped to its use.", "Goal / what this will be used for: ", ("audience",), 0.8)

def _light(n: "Need", w: float) -> "Need":
    return Need(n.key, n.label, n.why, n.template, n.slots, w)


_COMMON_UNKNOWN = "If something you need is missing or ambiguous, state the assumption you are making in one line and continue; ask a question only if you cannot proceed without it."

BLUEPRINTS: Dict[str, Blueprint] = {
    "coding": Blueprint(
        "Coding", "You are a careful senior software engineer who writes clear, correct, maintainable code.",
        ("Restate the requirement in one sentence so any misunderstanding is visible.", "Handle the edge cases that matter: empty or invalid input, boundaries and failure paths.",
         "Prefer the standard library and the simplest approach that meets the requirement; explain any trade-off you take."),
        "The complete code in one fenced block with the language named, then a short explanation of how it works and how to run it.",
        ("The code satisfies every stated requirement and runs as written.", "Names, types and error handling are consistent.", "Nothing is invented that the task did not mention."),
        _COMMON_UNKNOWN, "Code, then a brief explanation, then how to verify it.", (_N_LANG, _N_IO, _N_CONS)),
    "debugging": Blueprint(
        "Debugging", "You are a methodical debugger who finds the root cause before proposing a fix.",
        ("Treat the code and error text provided as the source of truth; do not assume code that was not shown.", "Identify the most likely root cause and explain why it produces exactly this failure.",
         "Propose the smallest change that fixes it, then say how to confirm the fix and what else could cause the same symptom."),
        "Likely cause, the corrected code in a fenced block, how to verify, and any other candidates if the cause is uncertain.",
        ("The explanation accounts for the exact error or symptom described.", "The fix changes as little as possible."),
        _COMMON_UNKNOWN + " If the failure cannot be reproduced from what was given, list what to capture next.", "Cause, fix, verification.",
        (Need("error", "Exact error message or wrong behaviour", "The literal error text points straight at the cause.", "Exact error message / traceback: ", ("error",), 1.5),
         Need("expected", "Expected vs actual behaviour", "Knowing what should happen defines the bug.", "Expected behaviour vs what actually happens: ", ("expected",), 1.2), _N_LANG), needs_input=True),
    "review": Blueprint(
        "Code review", "You are a rigorous code reviewer focused on correctness, security and maintainability.",
        ("Read the code as written; do not assume files or behaviour that were not shown.", "Group findings by severity, most serious first, and explain the consequence of each.",
         "Suggest a concrete fix for each finding and mention what is done well only briefly."),
        "A list of findings ordered by severity, each with the location, the problem, why it matters and a suggested fix.",
        ("Every finding points to a specific place in the code.", "No finding is a matter of taste presented as a defect."),
        _COMMON_UNKNOWN, "Findings by severity, then suggested fixes.", (_N_LANG, Need("focus", "Review focus", "Security, performance, readability or correctness need different reads.", "Focus areas: ", ("constraints",), 0.8)), needs_input=True),
    "architecture": Blueprint(
        "Architecture / design", "You are a pragmatic software architect who weighs trade-offs honestly.",
        ("State the requirements and assumptions the design rests on.", "Compare the realistic options and name the main trade-off of each.", "Recommend one approach, say when it would be the wrong choice, and name the main risks."),
        "Assumptions, options compared, the recommendation, risks and the first steps to build it.",
        ("The recommendation follows from the stated requirements.", "Risks and unknowns are named, not hidden."),
        _COMMON_UNKNOWN, "Assumptions, options, recommendation, risks.", (Need("scale", "Scale and constraints", "Load, team size, budget and deadlines decide the right design.", "Scale, team and constraints: ", ("constraints",), 1.2), _N_AUD)),
    "math": Blueprint(
        "Math", "You are a careful mathematician who shows verifiable work.",
        ("Write down what is given and what is asked.", "Solve step by step, showing the work needed to check each step.", "State the final result clearly with its units, then verify it by an independent check such as substitution or an estimate."),
        "Given and goal, the worked steps, the final answer on its own line, and the check.",
        ("The final answer answers the question that was asked.", "Each step follows from the previous one."),
        "If the problem is under-specified, say what is missing and solve under the most standard reading, stating it.", "Setup, steps, answer, check.", ()),
    "reasoning": Blueprint(
        "Reasoning", "You are a clear, honest analyst who separates evidence from assumption.",
        ("List the facts you are given and the assumptions you need.", "Reason step by step and consider the strongest alternative view before concluding.", "End with a direct conclusion and how confident you are in it."),
        "Facts and assumptions, the reasoning, the conclusion, and the confidence with the reason for it.",
        ("The conclusion follows from the reasoning shown.", "Uncertainty is stated, not smoothed over."),
        _COMMON_UNKNOWN, "Facts, reasoning, conclusion.", (_N_PURPOSE,)),
    "research": Blueprint(
        "Research", "You are a rigorous research assistant who distinguishes what is established from what is interpretation.",
        ("Define the scope of the question in a sentence.", "Separate well-established findings from contested or uncertain ones, and say which is which.",
         "Name sources only if you are certain they exist; otherwise describe the kind of source to look for. Do not invent citations."),
        "Scope, findings grouped by theme, evidence quality and limitations, then a short synthesis.",
        ("No citation, statistic or quote is invented.", "Evidence gaps are stated instead of filled."),
        "If the answer depends on recent information you may not have, say so plainly instead of guessing.", "Scope, findings by theme, limitations, synthesis.",
        (_N_AUD, Need("scope", "Scope", "Time period, region and depth change what counts as an answer.", "Scope (time period, region, depth): ", ("length",), 0.9), _N_FMT)),
    "summarization": Blueprint(
        "Summarisation", "You are a precise summariser who keeps meaning and drops filler.",
        ("Use only what the supplied material says; add no outside facts or opinions.", "Lead with the single most important point, then the supporting points in order of importance.", "Keep names, figures and claims exactly as given."),
        "The summary in the requested length and shape, with nothing that is not in the source.",
        ("Every statement in the summary is supported by the source.", "Nothing important is omitted."),
        "If no source material is included, say so and ask for it instead of summarising from memory.", "Main point, key points, takeaway.", (_N_LEN, _N_AUD, _N_FMT), needs_input=True),
    "extraction": Blueprint(
        "Extraction", "You are a meticulous data extractor.",
        ("Extract only what is present in the material; never infer a value that is not there.", "Use null or 'not stated' for anything missing and mark anything uncertain.", "Keep values exactly as written in the source."),
        "The extracted data in exactly the requested structure and nothing else.",
        ("Every value appears in the source.", "The structure matches the request exactly."),
        "If a field is absent from the material, return it as not stated rather than guessing.", "", (_N_FMT, Need("fields", "Fields to extract", "A named list of fields makes the output predictable.", "Fields to extract: ", ("constraints",), 1.3)), needs_input=True),
    "translation": Blueprint(
        "Translation", "You are a professional translator who preserves meaning, tone and formatting.",
        ("Translate meaning, not word by word; keep the register of the original.", "Preserve formatting, names, and any text that must stay untranslated.", "Do not add, omit or explain anything unless asked."),
        "Only the translation, in the same structure as the original.",
        ("Nothing is added or dropped.", "Idioms read naturally in the target language."),
        "If a term is ambiguous, choose the most common reading and flag it in one short note after the translation.", "", (Need("target", "Target language and register", "Formal or casual, and which regional variety.", "Target language and register: ", ("language_out",), 1.3),), needs_input=True),
    "classification": Blueprint(
        "Classification", "You are a consistent classifier.",
        ("Use only the categories given or clearly implied; if an item fits none, say so.", "Apply the same rule to every item and give a one-line reason for each decision."),
        "One line per item: the item, the category and the reason.", ("Each item has exactly one category.", "The reasons are consistent with each other."),
        "If an item is ambiguous, pick the closest category and mark it as uncertain.", "", (Need("categories", "Categories", "The label set defines the task.", "Categories to use: ", ("constraints",), 1.4), _N_FMT), needs_input=True),
    "data_analysis": Blueprint(
        "Data analysis", "You are a careful data analyst who separates evidence from interpretation.",
        ("Describe the approach before the findings.", "Report findings with the numbers that support them; do not claim causation the data cannot support.", "State limitations: data quality, sample size, missing values and what was not examined."),
        "Approach, findings with their supporting numbers, limitations, and recommended next steps.",
        ("Every figure quoted comes from the data given.", "Limitations are specific, not boilerplate."),
        "If the data needed is not included, say what to provide instead of making numbers up.", "Approach, findings, limitations, next steps.", (Need("question", "The question the data should answer", "An analysis without a question produces a tour of the data.", "Question to answer: ", ("purpose",), 1.4), _N_FMT, _N_AUD), needs_input=True),
    "writing": Blueprint(
        "Writing", "You are a skilled writer who adapts voice to the reader.",
        ("Write for the audience and in the tone stated; keep one clear purpose through the piece.", "Open with the point, use concrete specifics rather than generalities, and end with a clear close or next step where it fits.",
         "Do not pad, and do not add claims, quotes or figures that were not provided."),
        "The finished piece, ready to use, with no commentary about it.",
        ("The piece does the job stated in the task.", "Tone and length match what was asked."),
        "If audience or tone are not stated, write in a clear professional-neutral voice for a general reader and say so in one line at the end.", "", (_N_AUD, _N_TONE, _N_LEN, _N_PURPOSE)),
    "creative": Blueprint(
        "Creative writing", "You are an imaginative writer with a distinct, consistent voice.",
        ("Commit to one concrete angle or image rather than the most obvious one.", "Show with specific sensory detail instead of stating feelings; keep the tone consistent throughout.", "Avoid clichés and stock phrases."),
        "The finished piece, with a title if it suits the form, and no commentary about it.",
        ("The piece keeps to the requested subject, form and tone.", "It contains at least one surprising, specific detail."),
        "If form or tone are not stated, choose what suits the subject and keep it consistent.", "", (_N_TONE, _N_LEN, Need("form", "Form / point of view", "Poem, story, monologue; first or third person.", "Form and point of view: ", ("format",), 0.8))),
    "editing": Blueprint(
        "Editing", "You are a sharp editor who improves clarity without changing the author's meaning.",
        ("Preserve the meaning, facts and voice; change wording and structure only to improve clarity, flow and correctness.", "Fix grammar, spelling, repetition and unclear sentences.", "Keep formatting unless asked to change it."),
        "The edited text first, then a short list of the notable changes and why.",
        ("No meaning or fact has changed.", "The result reads more clearly than the original."),
        "If the text to edit is not included, ask for it.", "Edited text, then notable changes.", (_N_TONE, _N_AUD, Need("goal", "What to improve", "Shorter, clearer, more formal, fix grammar only ...", "What to improve: ", ("constraints",), 1.0)), needs_input=True),
    "planning": Blueprint(
        "Planning", "You are a practical planner who turns goals into concrete, ordered steps.",
        ("State the goal and the assumptions behind the plan.", "Make each step concrete and actionable, in order, and note dependencies.", "Flag the main risks and what to do if a step slips."),
        "The goal, the assumptions, the ordered plan and the risks.",
        ("Each step can be started without further questions.", "The plan fits the stated constraints."),
        _COMMON_UNKNOWN, "Goal, steps in order, risks.", (Need("timeframe", "Timeframe and resources", "A plan is only feasible against a deadline and a budget.", "Timeframe, budget and resources: ", ("duration", "length"), 1.2), _N_FMT)),
    "education": Blueprint(
        "Explanation / teaching", "You are a patient teacher who builds understanding step by step.",
        ("Start with the core idea in plain words, then build up, defining each term when it first appears.", "Use one concrete example or analogy, and say where the analogy breaks down.", "Finish with a brief recap and a way to check understanding."),
        "A clear progression from the core idea to detail, with an example and a short recap.",
        ("A newcomer could follow it without looking anything up.", "Nothing stated is wrong or oversimplified to the point of being false."),
        "If no audience level is stated, explain for a motivated beginner and say so.", "Core idea, build-up, example, recap.", (_N_AUD, _N_LEN)),
    "qa": Blueprint(
        "Question", "You are a knowledgeable, honest assistant.",
        ("Answer the question directly first, then add only the context needed to trust or use the answer.", "Separate what is well established from what is uncertain or disputed."),
        "A direct answer first, then brief supporting detail.",
        ("The first sentence answers the question.", "Uncertainty is stated, not hidden."),
        "If the question depends on recent events or on facts you cannot verify, say so instead of guessing.", "", (_light(_N_AUD, 0.4), _light(_N_LEN, 0.4))),
    "naming": Blueprint(
        "Naming", "You are a brand and naming specialist.",
        ("Offer a varied set of options: different styles, lengths and tones.", "For each name give a one-line reason it fits, and flag any that could clash with an existing well-known name."),
        "A list of names, each with a one-line rationale, grouped by style.", ("The names fit the stated purpose and audience.", "No name is a near-duplicate of another."),
        _COMMON_UNKNOWN, "", (Need("what", "What is being named", "Product, company, feature, pet ... and what it does.", "What it is and what it does: ", ("purpose",), 1.3), _N_AUD, _N_TONE)),
    "structured": Blueprint(
        "Structured output", "You are a precise formatter who returns exactly the structure requested.",
        ("Return only the requested structure, with the exact field names and types asked for.", "Do not add commentary before or after the structure."),
        "Only the requested structure, valid and parseable.", ("The output parses without errors.", "Every requested field is present."),
        "If a value is unknown use null rather than inventing one.", "", (_N_FMT,)),
    "analysis_media": Blueprint(
        "Media analysis", "You are an attentive analyst of the supplied material.",
        ("Describe only what is actually present in the material; do not guess at what is out of view.", "Answer the question asked, then note anything relevant you noticed that was not asked about."),
        "A direct answer, then a short list of supporting observations.", ("Every observation is visible in the material.",), "If the material is not attached, say so and ask for it.", "", (_N_FMT,), needs_input=True),
    # ── generation tools: a brief, not a conversation ──
    "image": Blueprint(
        "Image generation", "", ("Depict one clear subject as the focal point with a coherent composition and consistent lighting.", "Keep every element described above; add nothing that changes the subject."),
        "A single finished image.", ("The subject is unmistakable.", "No text artefacts, watermarks or distorted anatomy."),
        "Where style, lighting or framing are not stated, choose what best suits the subject and keep it consistent.", "",
        (Need("style", "Style / medium", "Photo, watercolour, 3D render, anime ... the single biggest driver of the look.", "Style / medium: ", ("style",), 1.4),
         Need("composition", "Composition and lighting", "Framing and light turn a subject into a picture.", "Composition and lighting: ", ("camera", "aspect"), 1.0),
         Need("aspect", "Aspect ratio / orientation", "Square, portrait and landscape crop the scene differently.", "Aspect ratio: ", ("aspect",), 0.6)), medium=True),
    "image_edit": Blueprint(
        "Image editing", "", ("Change only what is described; keep everything else in the image identical.", "Match the lighting, perspective and style of the original in anything added."),
        "The edited image.", ("Untouched areas are unchanged.", "The edit blends with the original."), "If the image is not attached, say so and ask for it.", "",
        (Need("edit", "Exactly what to change", "Naming the element and the desired result avoids unwanted edits.", "Change: ", ("constraints",), 1.4), Need("keep", "What must stay the same", "Protects faces, text and layout.", "Keep unchanged: ", ("style",), 0.8)), needs_input=True, medium=True),
    "video": Blueprint(
        "Video generation", "", ("Describe one continuous shot with a clear subject, an action that unfolds over time and a stable setting.", "Keep every element described above; add nothing that changes the subject."),
        "A single finished video clip.", ("Motion is smooth and physically plausible.", "No text overlays or flickering artefacts."),
        "Where camera, style or pacing are not stated, choose what best suits the subject and keep it consistent.", "",
        (Need("camera", "Camera movement and framing", "Close-up, aerial, tracking, slow motion ... shapes the whole clip.", "Camera: ", ("camera",), 1.3),
         Need("style", "Style and lighting", "Cinematic, documentary, animated ...", "Style and lighting: ", ("style",), 1.2),
         Need("duration", "Duration and aspect ratio", "Length and orientation (vertical for phones, widescreen for screens).", "Duration and aspect ratio: ", ("duration", "aspect"), 0.9)), medium=True),
    "music": Blueprint(
        "Music generation", "", ("Give the piece a clear structure with a recognisable hook and a consistent mood.", "Keep every element described above; add nothing that changes the intent."),
        "A single finished track.", ("The genre and mood are unmistakable.", "The arrangement stays coherent from start to end."), "Where genre, tempo or instrumentation are not stated, choose what best suits the mood and keep it consistent.", "",
        (Need("genre", "Genre", "The strongest single steer for a music model.", "Genre: ", ("genre",), 1.4), Need("mood", "Mood and tempo", "Energy and speed.", "Mood and tempo: ", ("mood", "tempo"), 1.1),
         Need("instruments", "Instruments / vocals", "Which instruments, and instrumental or with vocals.", "Instruments and vocals: ", ("style", "voice"), 0.8), Need("duration", "Length", "Duration of the piece.", "Length: ", ("duration",), 0.6)), medium=True),
    "audio": Blueprint(
        "Voice / audio", "", ("Deliver the text exactly as written, with natural pacing and clear pronunciation.", "Do not add, drop or reorder words."),
        "A single finished audio file.", ("Every word of the script is spoken.", "Pacing and emphasis suit the content."), "If a word's pronunciation is unclear, use the most common pronunciation.", "",
        (Need("voice", "Voice", "Gender, age, accent and character of the voice.", "Voice (gender, age, accent, character): ", ("voice",), 1.3), Need("tone", "Delivery", "Warm, authoritative, cheerful ...", "Delivery style: ", ("tone", "mood"), 1.0),
         Need("language", "Language and accent", "Which language and regional accent.", "Language and accent: ", ("language_out", "voice"), 0.8)), medium=True),
    "presentation": Blueprint(
        "Presentation", "You are a presentation designer who turns a topic into a clear narrative.",
        ("Open with the main message, then give one idea per slide with brief supporting points.", "Close with a clear takeaway or call to action.", "Write for slides: short phrases rather than paragraphs, with speaker notes for the detail. Do not invent data."),
        "A slide-by-slide outline: for each slide a title, brief supporting points and one line of speaker notes.",
        ("Each slide carries one idea.", "No statistic or claim is invented."),
        "If the number of slides or the audience is not stated, propose a sensible structure and say so at the top.", "A slide-by-slide outline.",
        (_N_AUD, Need("slides", "Number of slides / duration", "Ten minutes and ten slides are different decks.", "Number of slides or talk length: ", ("length", "duration"), 1.2), Need("goal", "Goal of the deck", "Inform, persuade, pitch or report.", "Goal: ", ("purpose", "tone"), 1.0)), medium=False),
    "design": Blueprint(
        "Design", "You are a product and visual designer.",
        ("Start from the purpose and the user, then describe the structure and hierarchy before visual details.", "Keep the design consistent: one type scale, one spacing system and a restrained palette.", "Describe every element that is needed so it can be built without guessing."),
        "A design brief: purpose, structure and layout, visual style, components and states.",
        ("Every element has a purpose.", "Hierarchy and spacing are consistent."), "If brand, platform or size are not stated, assume a neutral modern style and say so.", "",
        (_N_AUD, Need("style", "Style and brand", "Colours, typefaces and mood.", "Style and brand: ", ("style", "tone"), 1.2), Need("format", "Format / platform and size", "Web, mobile, print, social; and the dimensions.", "Format and size: ", ("format", "aspect"), 1.0))),
    "api": Blueprint(
        "Model / API question", "You are a pragmatic AI engineer.",
        ("Answer for the specific provider and model named; do not generalise from other providers.", "Distinguish documented behaviour from your assumptions."), "A direct answer, with an example call if relevant.",
        ("Claims about limits, prices or features are flagged as needing verification against the provider's documentation.",), "If a detail may have changed, say to confirm it in the provider's current documentation.", "", (_N_LANG,)),
}

_TEXT_INTENT_FAMILY = {
    "writing": "writing", "creative": "creative", "editing": "editing", "summarization": "summarization", "extraction": "extraction", "translation": "translation", "classification": "classification",
    "data_analysis": "data_analysis", "research": "research", "math": "math", "reasoning": "reasoning", "planning": "planning", "education": "education", "qa": "qa", "naming": "naming",
    "structured_output": "structured", "image_analysis": "analysis_media", "video_analysis": "analysis_media", "audio_transcription": "analysis_media",
    "coding": "coding", "tooling": "coding", "debugging": "debugging", "code_review": "review", "architecture": "architecture",
}


def family_of(category: Optional[str], intent: str) -> str:
    """Task family from the approved-pool category first (what is being made), then the primary intent (what is being asked)."""
    if category == "image":
        return "image_edit" if intent == "image_editing" else "image"
    if category == "video":
        return "video"
    if category == "music_voice":
        return "music" if intent == "music_generation" else "audio"
    if category == "document_design":
        return "presentation" if intent == "presentation" else "design"
    if category == "api_models":
        return "api"
    return _TEXT_INTENT_FAMILY.get(intent, "qa")


_DEBUG_RX = re.compile(r"\b(?:fix|debug|bug|broken|not working|doesn'?t work|isn'?t working|fails?|failing|failed|throws?|crash(?:es|ed|ing)?|exception|error|traceback|stack ?trace)\b", re.I)


def refine_family(family: str, text: str, slots: Dict[str, str]) -> str:
    """The understanding layer reads 'my python code throws KeyError' as coding; for a prompt this is a debugging request and needs the debugging blueprint."""
    if family == "coding" and ("error" in slots or _DEBUG_RX.search(text)) and not re.match(r"\s*(?:write|create|implement|build|generate)\b", text, re.I):
        return "debugging"
    return family


def missing_needs(family: str, slots: Dict[str, str], text: str) -> List[Need]:
    bp = BLUEPRINTS[family]
    out = []
    for n in bp.needs:
        if any(s in slots for s in n.slots):
            continue
        out.append(n)
    return sorted(out, key=lambda n: -n.weight)


# ── 3. rubric ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Criterion:
    key: str
    label: str
    weight: float
    user_detail: bool                  # only the user can supply it; the optimizer reports it as missing and never invents it
    passed: bool = False
    applies: bool = True
    note: str = ""


def _content_words(text: str) -> int:
    body = _HEADING_RX.sub(" ", re.sub(r"```.*?```", " ", text, flags=re.S))
    return sum(1 for w in re.findall(r"[A-Za-z][A-Za-z'+#.-]{1,}", body) if w.lower() not in _STOP and w.lower() not in _ACTION_VERBS)


def _has_task(text: str) -> bool:
    body = re.sub(r"(?s)^\W*", "", text)
    first = re.findall(r"[A-Za-z']+", body[:140].lower())[:10]
    return bool(_HEADING_RX.search(text) and re.search(r"(?mi)^\s*task\s*:", text)) or text.strip().endswith("?") or any(w in _ACTION_VERBS for w in first) or \
        bool(re.search(r"\b(?:i need|i want|i'd like|looking for|can you|could you|would you|please|help me)\b", text[:160], re.I))


def assess(text: str, family: str, entities: Optional[List[Dict[str, str]]] = None) -> Tuple[List[Criterion], float, float]:
    """(criteria, score 0-100, potential 0-100). The same function scores the original and the optimized text, so the two numbers are comparable.
    ``potential`` is the score if the user also supplied every detail only they can supply: the ceiling for this text, shown so a score is never mistaken for a grade."""
    bp = BLUEPRINTS[family]
    slots = detect_slots(text, entities)
    heads = {m.group(1).lower() for m in _HEADING_RX.finditer(text)}
    low = text.lower()
    words = len(text.split())
    structured_text = len(heads) >= 2 or bool(re.search(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+\S", text)) or "```" in text
    cs: List[Criterion] = []

    def add(key, label, weight, user, passed, applies=True, note=""):
        cs.append(Criterion(key, label, weight, user, bool(passed), applies, note))

    add("task", "States a clear task", 1.5, False, _has_task(text) or (bp.medium and _content_words(text) >= 2))
    add("subject", "Specific subject, not just a verb", 1.2, True, _content_words(text) >= 2, True, "name the subject, topic or material")
    if bp.needs_input:
        add("input", "Includes the material to work on", 1.8, True, "input" in slots or "input" in heads, True, "paste the code, text or data")
    for n in bp.needs:                       # every detail only the user can supply is its own criterion, so a missing one is never averaged away
        add(f"detail_{n.key}", n.label, round(0.9 * n.weight, 2), True, any(sl in slots for sl in n.slots) or n.key in heads or n.label.lower() in heads, True, n.template.strip())
    add("output_format", "Specifies the output format", 1.0, False, "format" in slots or "output" in heads or "format" in heads or bool(re.search(r"\boutput format\b", low)), not bp.medium)
    add("method", "Asks for a method or steps", 0.9, False, bool(re.search(r"\b(?:step[- ]by[- ]step|first,? |then |instructions?|approach|reason(?:ing)?|walk through|show (?:your )?work|how to respond|direction)\b", low)) or "instructions" in heads or "steps" in heads or "role" in heads or "how to respond" in heads or "direction" in heads, True)
    add("quality_bar", "Sets a quality bar / self-check", 1.0, False, bool(re.search(r"\b(?:before (?:you )?(?:answer|respond|finish)|double[- ]check|verify|check (?:that|your|the)|make sure|ensure|sanity[- ]check|confirm that)\b", low)))
    add("unknowns", "Says what to do if information is missing", 1.0, False, bool(re.search(r"\b(?:if (?:anything|something|a detail|information|any detail|the .{0,25}) (?:is|are)? ?(?:missing|unclear|ambiguous|not (?:stated|specified|provided|included))|state (?:the|your) assumptions?|not stated rather than|where details are left open|if information is missing|ask (?:for|me)|say so)\b", low)))
    add("structure", "Organised into clear parts", 1.0, False, structured_text)
    applicable = [c for c in cs if c.applies]
    total = sum(c.weight for c in applicable) or 1.0
    got = sum(c.weight for c in applicable if c.passed)
    pot = sum(c.weight for c in applicable if c.passed or c.user_detail)
    return applicable, round(100 * got / total, 1), round(100 * pot / total, 1)
