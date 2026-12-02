"""Query understanding: intent, domain, complexity, requirements, ambiguity, risk, tokens.

Methodology (all deterministic, no external calls):

* Intents are scored from word-boundary lexical evidence. Each pattern family
  contributes ``min(distinct matches, 2) * weight``; scores are normalised by the
  strongest family. Several intents may be reported (primary + secondary).
* Domain is the family with the most distinct evidence; with fewer than two
  pieces of evidence the domain stays ``general`` (no forced classification).
* Complexity is a documented weighted sum of eight bounded features (see
  ``COMPLEXITY_WEIGHTS``). Ambiguity is deliberately *not* a complexity input.
* Token counts are heuristic estimates unless an exact tokenizer is available and
  are always labelled as such.
"""
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.routing_engine import ensemble as ensemble_mod
from app.services.routing_engine.types import (
    Ambiguity, ComplexityAssessment, Intent, QueryProfileV2, Requirement,
    RiskAssessment, RiskIndicator, TokenEstimate,
)

MAX_QUERY_CHARS = 50_000

# intent -> registry tags that satisfy it (capability or supported-task names)
INTENT_TAGS: Dict[str, Tuple[str, ...]] = {
    "qa": ("qa",), "reasoning": ("reasoning",), "math": ("math",), "coding": ("coding",),
    "debugging": ("coding",), "architecture": ("coding", "reasoning"),
    "writing": ("writing", "creative"), "editing": ("writing",), "creative": ("creative", "writing"),
    "summarization": ("summarization",), "translation": ("translation", "writing"),
    "data_analysis": ("analysis", "data-analysis"), "research": ("research", "analysis"),
    "extraction": ("analysis", "extraction"), "planning": ("reasoning", "planning"),
    "classification": ("analysis", "classification"), "education": ("education", "qa"),
    "image_analysis": ("multimodal", "vision"), "audio_transcription": ("audio",),
    "image_generation": ("image-generation",), "video_generation": ("video-generation",),
    "audio_generation": ("audio-generation",), "music_generation": ("music-generation",),
    "presentation": ("presentation",), "design": ("design",), "code_review": ("coding",), "tooling": ("coding",), "naming": ("creative", "writing"), "structured_output": ("writing", "analysis", "qa"), "image_editing": ("image-generation", "image-editing"),
    "video_analysis": ("multimodal", "video"),
}
# intent -> legacy task_type string used across the existing API/UI
INTENT_TASK_TYPE: Dict[str, str] = {
    "qa": "qa", "reasoning": "reasoning", "math": "math", "coding": "coding", "debugging": "coding",
    "architecture": "coding", "writing": "creative", "editing": "creative", "creative": "creative",
    "summarization": "summarization", "translation": "qa", "data_analysis": "analysis",
    "research": "research", "extraction": "analysis", "planning": "reasoning",
    "classification": "analysis", "education": "education", "image_analysis": "qa",
    "audio_transcription": "audio-generation", "image_generation": "image-generation",
    "video_generation": "video-generation", "audio_generation": "audio-generation",
    "music_generation": "music-generation", "presentation": "presentation", "design": "design",
    "image_editing": "image-generation", "video_analysis": "qa", "code_review": "coding", "tooling": "coding", "naming": "creative", "structured_output": "qa",
}
TASK_TYPE_TO_INTENT: Dict[str, str] = {
    "coding": "coding", "research": "research", "creative": "creative", "analysis": "data_analysis",
    "math": "math", "image-generation": "image_generation", "video-generation": "video_generation",
    "presentation": "presentation", "audio-generation": "audio_generation", "design": "design",
    "education": "education", "summarization": "summarization", "reasoning": "reasoning", "qa": "qa",
    "music-generation": "music_generation",
}
# generation intents hard-require a capability and modality
GENERATION_REQUIREMENTS: Dict[str, Tuple[List[str], List[str]]] = {
    "image_generation": (["image-generation"], ["image"]),
    "video_generation": (["video-generation"], ["video"]),
    "audio_generation": (["audio-generation"], ["audio"]),
    "music_generation": (["music-generation"], ["audio"]),
    "presentation": (["presentation"], ["presentation"]),
    "image_editing": (["image-generation"], ["image"]),
}

_GEN_VERB = r"(?:generate|create|make|draw|design|render|paint|illustrate|produce|compose|animate)"


def _rx(p: str) -> "re.Pattern":
    return re.compile(p, re.IGNORECASE)


INTENT_PATTERNS: Dict[str, List[Tuple["re.Pattern", float]]] = {
    "coding": [(_rx(r"\b(code|coding|css|html|flexbox|tailwind|stylesheet|bootstrap|webpack|npm|pip install|function|class|method|script|programm?(?:ing|er)?|algorithm|api|endpoint|sql|regex|python|javascript|typescript|java|c\+\+|c#|rust|golang|react|node\.?js|django|flask|fastapi|docker|kubernetes|git|unit tests?|refactor|implement(?:ation)?|compile|library|framework|database|cli)\b"), 1.0)],
    "tooling": [(_rx(r"\b(?:write|build|implement|create|make|develop)\b[^.?!\n]{0,30}\b(?:command[- ]line (?:tool|app|program|utility)|cli(?: tool| app)?|(?:small |simple )?(?:tool|utility|program|library|module|package|parser|crawler|scraper|bot|compiler|(?:python|bash|shell|node|js|powershell|ruby|perl) script|service|api))\b"), 2.4),
                (_rx(r"\b(?:in|using|with)\s+(?:go|golang|rust|c\+\+|java|kotlin|swift|typescript|python|node)\b|\bgo\s+(?:command|cli|program|code|function|service|module|package|struct|routine|channel)"), 1.2)],
    "code_review": [(_rx(r"\b(pull requests?|code review|review (?:my|this|the) (?:code|pr|diff|changes))\b"), 2.4)],
    "debugging": [(_rx(r"\b(debug\w*|bugs?|stack ?trace|traceback|exceptions?|segfault|segmentation fault|crash(?:es|ing)?|doesn'?t work|not working|stopped working|failing|fails|failed|throws?|how (?:do|can|should) i fix|re-?render\w*|infinite loop|endless(?:ly)?|memory leak|race condition|null ?pointer|off-by-one|undefined is not)\b"), 1.2),
                  (_rx(r"\b(race conditions?|data races?|deadlocks?|livelocks?|thread[- ]safe(?:ty)?|mutex(?:es)?|synchroni[sz]ation bugs?|concurrency bugs?)\b"), 2.4),
                  (_rx(r"\b(?:query|function|code|script|endpoint|page|app|loop|program)\b[^.?!\n]{0,25}\b(?:is|runs?|got|so|too|very)\s+(?:very |so |too )?slow\b|\b(bottlenecks?|performance (?:issue|problem|regression)s?|slow quer(?:y|ies)|n\+1 quer\w+)\b"), 2.0),
                  (_rx(r"\b\w*error\b"), 0.8), (_rx(r"```"), 0.6),
                  (_rx(r"\b(?:tests?|builds?|pipelines?|jobs?|ci)\b[^.?!\n]{0,40}\b(?:fail\w*|flaky|time[sd]? ?out|intermittent\w*)\b|\bflaky tests?\b|\bCORS\b|\bblocked by cors\b|\bcors policy\b"), 2.4)],
    "architecture": [(_rx(r"\b(architecture|system design|design patterns?|microservices?|scalab(?:le|ility)|distributed|high availability|event[- ]driven|schema design|load balanc\w+|fault[- ]tolerant|kafka|replication|message queues?|data pipelines?|order pipelines?)\b"), 1.2)],
    "math": [(_rx(r"\b(prove|proofs?|theorem|lemma|corollary|show that|irrational|rational numbers?)\b"), 2.0),
             (_rx(r"\b(solve|equations?|integral|derivative|matrix|matrices|probability|algebra|geometry|calculus|eigen\w*|differential|factori[sz]e|calculate|compute|mathematic\w*|olympiad|inequalit(?:y|ies)|prime numbers?|primes|fibonacci|number theory|combinatoric\w*|polynomials?|logarithms?|trigonometr\w*|converge\w*|diverge\w*|derive|derivation|closed form|generating functions?)\b"), 1.0),
             (_rx(r"\d\s*[\+\-\*/\^=]\s*[\d(]"), 1.0), (_rx(r"\b[a-z]\s*\^\s*\d"), 1.0)],
    "writing": [(_rx(r"\b(?:write|draft|compose|prepare|create|generate|make|need|send)\b[^.?!\n]{0,30}\b(email|e-mail|letter|essay|blog|article|speech|cover letter|press release|newsletter|memo|report|proposal|post)\b|\b(?:an?|the)\s+(?:formal\s+|short\s+)?(?:email|e-mail|letter|essay|blog post|article|speech|memo)\s+(?:to|about|for|on)\b"), 1.4),
                (_rx(r"\b(draft|compose)\b"), 0.6),
                (_rx(r"\b(?:write|draft)\b[^.?!\n]{0,20}\b(description|caption|summary|paragraph|blurb|copy)\b"), 1.6)],
    "creative": [(_rx(r"\b(story|poem|lyrics?|fiction|narrative|characters?|plot|screenplay|slogan|tagline|brainstorm|creative)\b"), 1.2),
                 (_rx(r"\b(poems?|poetry|haikus?|sonnets?|limericks?|verses?|short stor(?:y|ies)|fables?|rhymes?)\b"), 1.8)],
    "editing": [(_rx(r"\b(?:review|check|correct|fix|polish)\b[^.?!\n]{0,30}\b(?:grammar|spelling|typos?|mistakes|essay|paragraph|writing|draft)\b"), 1.8),
                (_rx(r"\b(proofread|rewrite|rephrase|paraphrase|edit|fix (?:the )?grammar|improve (?:the )?(?:wording|tone|grammar)|make (?:it|this) (?:more )?(?:concise|formal|professional|shorter))\b"), 1.4)],
    "summarization": [(_rx(r"\b(summari[sz]e|summary|summarisation|summarization|tl;?dr|key points|condense|recap|abstract)\b"), 1.6)],
    "translation": [(_rx(r"\b(translate|translation|translating)\b"), 2.0)],
    "data_analysis": [(_rx(r"\b(dataset|data ?frames?|csv|spreadsheet|columns?|rows?|anomal(?:y|ies)|outliers?|regression|correlation|statistic(?:s|al)|pivot|trends?|cohorts?|forecast\w*|a/b test|aggregate)\b"), 1.0),
                      (_rx(r"\b(charts?|graphs?|plots?|histograms?|visuali[sz]\w+|heat ?maps?|scatter ?plots?)\b"), 1.4)],
    "research": [(_rx(r"(?<![-\w])(research|literature review|sources?|citations?|cite|references|state of the art|survey of|evidence|studies|latest developments|research papers?|papers)\b"), 1.0),
                 (_rx(r"\b(?:identify|find|list|summari[sz]e|discuss)\b[^.?!\n]{0,25}\b(?:limitations?|gaps|weaknesses|open problems|existing approaches|prior work)\b"), 1.6)],
    "extraction": [(_rx(r"\b(extract|parse|pull out|named entities|identify all|pull (?:\w+ ){1,4}out)\b"), 1.4)],
    "planning": [(_rx(r"\b(plan|roadmap|schedule|itinerary|strategy|milestones?|timeline)\b"), 1.0),
                (_rx(r"\b(?:study|learning|training|meal|workout|project|migration|rollout) (?:plan|schedule)\b"), 1.6), (_rx(r"\b\d+[- ](?:day|week|month)s?\b"), 0.8)],
    "classification": [(_rx(r"\b(classify|categori[sz]e|sentiment|which category|label (?:each|these|the))\b"), 1.4)],
    "reasoning": [(_rx(r"\b(why|explain|reason(?:ing)?|analy[sz]e|compare|evaluate|assess|argue|critique|implications?|pros and cons|trade-?offs?|justify|derive|infer|deduce|puzzle|logic(?:al)?)\b"), 0.8)],
    "education": [(_rx(r"\b(teach|lesson|tutorial|beginner|eli5|walk me through|for a (?:child|student|beginner|kid)|quiz me|learn)\b"), 1.2),
                  (_rx(r"\bto an? (?:\w+ )?(?:year[- ]old|child|kid|beginner|novice|layperson)\b"), 1.6)],
    "qa": [(_rx(r"\b(?:which|what|suggest|recommend|best)\b[^.?!\n]{0,40}\b(?:models?|llms?|apis?|providers?|platforms?|model hubs?)\b(?![^.?!\n]{0,40}\b(?:research|papers?|literature|studies|approaches|architectures?|routing)\b)"), 2.2)],
    "naming": [(_rx(r"\b(?:suggest|come up with|brainstorm|generate|give me|think of|need|create|propose|find)\b[^.?!\n]{0,30}\b(names?|titles?|taglines?|slogans?|brand names?|domain names?)\b|\b(names?|naming ideas?) (?:for|ideas for) (?:my|our|a|an|the)\b"), 3.0)],
    "structured_output": [(_rx(r"\b(markdown tables?|(?:as|in|into) (?:a )?(?:markdown )?tables?|tabular|(?:valid|well-formed|as|in|return|output|generate)\s+(?:a\s+)?json|json schema|matching (?:the|this|a) schema|(?:as|in|into) yaml|(?:as|in|into) csv)\b"), 3.0)],
    "image_generation": [(_rx(r"\b" + _GEN_VERB + r"\b[^.?!\n]{0,40}\b(image|picture|illustration|logo|poster|photo|icon|artwork|portrait|wallpaper|banner)s?\b"), 3.0),
                         (_rx(r"\btext[- ]to[- ]image\b"), 3.0),
                         (_rx(r"\b" + _GEN_VERB + r"\b[^.?!\n]{0,40}\b(watercolou?r|oil painting|sketch|drawing|painting|mural|cartoon|comic|avatar|sticker|thumbnail|concept art|landscape)\b"), 3.0),
                         # a noun-phrase request with no verb ("realistic image of a car", "car image, photorealistic")
                         (_rx(r"\b(?:image|picture|illustration|artwork|render|wallpaper|logo|poster)s?\s+of\b"), 2.2),
                         (_rx(r"\b(?:realistic|photo-?realistic|cartoon|animated|anime|3d|hd)\s+(?:image|picture|photo|illustration|render)s?\b"), 2.2),
                         (_rx(r"\b(?:image|picture|photo|illustration)s?\b[^.?!\n]{0,12}\b(?:realistic|photo-?realistic|cartoon|animated|anime)\b"), 2.2)],
    "video_generation": [(_rx(r"\b" + _GEN_VERB + r"\b[^.?!\n]{0,40}\b(video|film|animation|clip|animated|reel|trailer|footage|short film)\b"), 3.0),
                         (_rx(r"\b(?:animate|turn|convert|make|bring)\b[^.?!\n]{0,40}\b(?:photo(?:graph)?|image|picture|drawing)s?\b[^.?!\n]{0,40}\b(video|clip|animation|movie)\b"), 3.0)],
    "audio_generation": [(_rx(r"\b" + _GEN_VERB + r"\b[^.?!\n]{0,40}\b(audio|voice-?over|sound effects?|narration)\b"), 3.0),
                         (_rx(r"\b(text[- ]to[- ]speech|tts|speech synthesis|voice[- ]?over|synthetic voice|ai voice|voice clon\w+|audiobook)\b"), 1.8),
                         (_rx(r"\b(?:generate|create|make|produce|synthesi[sz]e)\s+(?:a\s+|some\s+)?(speech|spoken audio|voice-?over|narration)\b|\bspeech from (?:this |the |my )?(?:text|script)\b"), 3.0),
                         (_rx(r"\b(?:convert|turn|read|speak|say)\b[^.?!\n]{0,40}\b(?:to|into|aloud as)\s+(speech|audio|a voice|spoken)\b"), 3.0)],
    "music_generation": [(_rx(r"\b" + _GEN_VERB + r"\b[^.?!\n]{0,40}\b(music|song|soundtrack|melody|beat|tune|jingle|instrumental|composition|symphony|lullaby|anthem|ballad|ringtone|theme song)\b"), 3.0),
                         (_rx(r"\b(?:sing|hum|rap)\b[^.?!\n]{0,30}\b(?:song|birthday|lullaby|anthem|ballad|jingle|voice|lyrics)\b"), 3.0),
                         (_rx(r"\b(music(?:al)? (?:composition|production|generation|creation)|compos(?:e|ing|ition)s? (?:of )?(?:music|a song|a score|a piece)|(?:background|film|movie|game|cinematic) (?:music|score)|soundtrack|instrumental|lo-?fi beats?|text[- ]to[- ]music)\b"), 3.0),
                         (_rx(r"\bwrite\b[^.?!\n]{0,20}\b(track|beat|tune|jingle|instrumental|soundtrack)\b|\b(lo-?fi|chillhop|edm|techno|jazz|ambient)\s+(?:track|beat|song|music)s?\b"), 3.0),
                         (_rx(r"\b(?:(?:piano|guitar|violin|cello|saxophone|flute|orchestra\w*|synth\w*|drum ?kit)\b[^.?!\n]{0,40}\b(?:music|song|track|melody|score|piece|composition|soundtrack)|(?:music|song|track|melody|score|piece|composition|soundtrack)\b[^.?!\n]{0,40}\b(?:piano|guitar|violin|cello|saxophone|flute|orchestra\w*|synth\w*))\b"), 1.0)],
    "presentation": [(_rx(r"\b(presentation|slide deck|slides|powerpoint|pitch deck)\b"), 3.0)],
    "design": [(_rx(r"\b" + _GEN_VERB + r"\b[^.?!\n]{0,40}\b(dashboard|web ?site|prototype|wireframes?|mock-?ups?|landing page|user interface|ui|ux|diagram|flow ?chart|infographic|brand kit|app screens?|layout)s?\b"), 3.0),
               (_rx(r"\b(wireframes?|mock-?ups?|prototype|figma|design system|landing page|user interface|architecture diagram|sequence diagram|flow ?chart)\b"), 1.6)],
    "image_editing": [(_rx(r"\b(?:edit|retouch|enhance|restore|colori[sz]e|upscale|touch up|crop|remove|replace)\b[^.?!\n]{0,30}\b(photo(?:graph)?s?|images?|pictures?|selfie|portrait|background)\b"), 3.0)],
    "video_analysis": [(_rx(r"\b(?:this|the|attached|uploaded)\s+(video|clip|footage|recording|youtube video)\b"), 3.0)],
    "image_analysis": [(_rx(r"\b(this|the|attached|uploaded)\s+(?:image|photo(?:graph)?|picture|screenshot|diagram)\b"), 2.0)],
    "audio_transcription": [(_rx(r"\b(transcribe|transcription|speech[- ]to[- ]text)\b"), 3.0)],
}

DOMAIN_STRONG: Dict[str, "re.Pattern"] = {
    "computer_science": _rx(r"\b(python|javascript|typescript|rust|golang|c\+\+|sql|regex|hash ?map|http|api|algorithm|compiler|segfault|microservices?|kubernetes|docker|concurren\w+|async\w*|crawler|embedding models?|chatbot|open[- ]weights?|llms?|rag|vector (?:search|database)|recursion|data structures?|linked list|binary tree|postgres\w*|mongodb|mysql|redis|nosql|kafka|react|node\.?js|django|jest|git)\b"),
    "mathematics": _rx(r"\b(prove|proofs?|theorem|olympiad|mathematic\w*|prime numbers?|inequalit(?:y|ies)|calculus|algebra|eigen\w*|integral|derivative|fibonacci|generating functions?|equation)\b|\d\s*[\+\-\*/\^]\s*\d"),
    "science": _rx(r"\b(physics|chemistry|biology|quantum|photosynthesis|relativity|boiling point|sky is blue|gravity|molecule|dna|planet|schwarzschild)\b"),
    "education": _rx(r"\b(study plan|curriculum|syllabus|homework|lesson plan)\b"),
    "business": _rx(r"\b(cover letter|resume|job application|business plan|marketing|startup)\b"),
    "creative": _rx(r"\b(short story|poem|novel|screenplay|lyrics)\b"),
}

DOMAIN_PATTERNS: Dict[str, "re.Pattern"] = {
    "computer_science": _rx(r"\b(code|software|algorithm|function|api|database|python|javascript|java|sql|bug|compile|server|frontend|backend|kubernetes|docker|git|programming|devops|machine learning|neural network)\b"),
    "mathematics": _rx(r"\b(equation|integral|derivative|matrix|probability|theorem|proof|algebra|geometry|calculus|statistics|eigen\w*)\b"),
    "science": _rx(r"\b(physics|chemistry|biology|quantum|molecule|atom|experiment|hypothesis|evolution|genetics|neuroscience|astronomy|ecosystem)\b"),
    "medical": _rx(r"\b(medical|disease|symptoms?|diagnos\w+|treatment|medication|patient|clinical|surgery|therapy|dosage|prescri\w+)\b"),
    "legal": _rx(r"\b(law|legal|contract|regulation|compliance|court|liability|statute|jurisdiction|attorney|lawsuit|gdpr)\b"),
    "finance": _rx(r"\b(finance|financial|invest\w*|stock|portfolio|loan|mortgage|tax|revenue|budget|valuation|accounting|trading)\b"),
    "business": _rx(r"\b(business|marketing|customers?|strategy|startup|sales|product roadmap|stakeholders?|kpi|market(?:ing)?)\b"),
    "education": _rx(r"\b(student|teacher|curriculum|lesson|classroom|exam|syllabus|homework|school)\b"),
    "creative": _rx(r"\b(story|poem|novel|fiction|lyrics|screenplay|character|plot|artwork|design)\b"),
}

COMPLEXITY_WEIGHTS: Dict[str, float] = {
    "subtasks": 0.13, "constraints": 0.09, "reasoning_depth": 0.17, "technical_depth": 0.11, "context_size": 0.08,
    "intent_breadth": 0.06, "output_demand": 0.05, "structured_output": 0.03,
    "difficulty_markers": 0.08, "precision": 0.06, "domain_specificity": 0.06, "consequence": 0.08,
}
# Score thresholds for the weighted sum. Floors (see _FLOORS) can only raise a band, never lower it.
COMPLEXITY_BANDS = (("simple", 0.15), ("moderate", 0.30), ("complex", 0.48))
_ACTION_VERBS = _rx(r"\b(analy[sz]e|identify|explain|compare|write|implement|list|summari[sz]e|design|evaluate|generate|create|build|fix|calculate|derive|prove|plan|extract|translate|convert|optimi[sz]e|review|recommend|describe|detect|report)\b")
_CONSTRAINT_MARKERS = _rx(r"\b(must|should|only|exactly|at most|at least|no more than|without|avoid|do not|don'?t|ensure|limit|never|always|required?)\b|\b(?:under|within|in)\s+\d+\s+(?:words|sentences|bullets|lines|paragraphs)\b")
_REASONING_CUES = _rx(r"\b(prove|derive|trade-?offs?|justify|step[- ]by[- ]step|edge cases?|invariants?|complexity analysis|optimi[sz]e|compare|why|root cause|rigorous|formal(?:ly)?)\b")
_TECH_TERMS = _rx(r"\b(distributed systems?|concurren\w+|race conditions?|deadlocks?|transformers?|consensus|kubernetes|compiler|cryptograph\w+|differential equations?|bayesian|eigen\w*|neural networks?|machine learning|microservices?|sharding|big o|lock-?free|linearizab\w+|gradient|async\w*|rate[- ]limit\w*|exponential backoff|idempot\w+|multi-?thread\w*|parallel\w*|oauth|websockets?|general relativity|schwarzschild|generating functions?)\b")
_DIFFICULTY_MARKERS = _rx(r"\b(hard|difficult|challenging|olympiad|advanced|rigorous\w*|research[- ]level|non-?trivial|graduate[- ]level|phd|from first principles|formal(?:ly)?|exhaustive\w*)\b")
_PROOF_CUES = _rx(r"\b(prove|proof|derive|derivation|show that|demonstrate that)\b")
_STRONG_REASONING_CUES = _rx(r"\b(prove|derive|rigorous\w*|step[- ]by[- ]step|each step|justify|formal(?:ly)?|trade-?offs?|linearizab\w+)\b")
_PRECISION_MARKERS = _rx(r"\b(accurate\w*|precise\w*|exact\w*|correct\w*|rigorous\w*|verify|double[- ]check|no mistakes|production[- ]ready)\b")
_REGULATED = {"medical": 1.0, "legal": 1.0, "finance": 0.8, "science": 0.4, "mathematics": 0.4, "computer_science": 0.3}
_ENUM_SPLIT = _rx(r",\s*(?:and\s+|or\s+)?|\s+(?:and|plus|as well as)\s+")

_LENGTH_RX = _rx(r"\b(?:under|within|less than|at most|no more than|no longer than|not exceed|not to exceed|must not exceed|max(?:imum)?(?: of)?|up to)\s+(\d{1,5})\s*(words|sentences|characters|tokens|lines|paragraphs|bullets|slides)\b")
_EXACT_LEN_RX = _rx(r"\b(?:in|exactly|about|around)\s+(\d{1,4})\s+(words|sentences|bullets|bullet points|paragraphs|slides)\b")
_LANG_CODE_RX = _rx(r"\b(python|javascript|typescript|java|c\+\+|c#|rust|golang|sql|bash|php|ruby|kotlin|swift|matlab)\b")
_LANG_HUMAN_RX = _rx(r"\b(?:in|into|to)\s+(spanish|french|german|hindi|japanese|chinese|korean|italian|portuguese|arabic|russian)\b")
_FORMAT_RXS: List[Tuple[str, "re.Pattern"]] = [
    ("json", _rx(r"\b(json)\b")), ("table", _rx(r"\b(?:markdown |a )?tables?\b")),
    ("bullets", _rx(r"\bbullet(?:ed)?(?: points| list)?\b")), ("csv", _rx(r"\b(?:as|in|to|into|output|return|format)\s+(?:a\s+)?csv\b")), ("yaml", _rx(r"\b(?:as|in|to|into|output|return|format)\s+(?:a\s+)?yaml\b")),
]

_SECRET_RXS: List[Tuple["re.Pattern", str]] = [
    (_rx(r"\b(?:sk|pk|rk)-[A-Za-z0-9_\-]{16,}\b"), "api_key"),
    (_rx(r"\bAKIA[0-9A-Z]{16}\b"), "cloud_key"),
    (_rx(r"\bghp_[A-Za-z0-9]{30,}\b"), "vcs_token"),
    (_rx(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private_key"),
    (_rx(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), "jwt"),
    (_rx(r"\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token)\s*[:=]\s*\S{6,}"), "assigned_secret"),
]
_EMAIL_RX = _rx(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b")
_PHONE_RX = re.compile(r"(?<![\d.])(?:\+\d{1,3}[ -]?)?(?:\(\d{3}\)|\d{3})[ -]\d{3}[ -]\d{4}(?!\d)")
_SSN_RX = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_AADHAAR_RX = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
_CARD_RX = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_FIN_RX = _rx(r"\b(bank account|iban|routing number|credit card|salary|invoice|tax return|portfolio|mortgage|loan)\b")
_MED_RX = _rx(r"\b(diagnos\w+|symptoms?|medications?|dosage|prescri\w+|patient|treatment plan|lab results?)\b")
_LEGAL_RX = _rx(r"\b(lawsuit|liability|legal advice|attorney|nda|gdpr|contract (?:dispute|clause))\b")
_SECURITY_RX = _rx(r"\b(exploit|vulnerabilit\w+|penetration test|malware|ransomware|phishing|zero-day|sql injection)\b")
_CONFIDENTIAL_RX = _rx(r"\b(confidential|internal use only|proprietary|trade secret|do not share|keep (?:this )?private|on[- ]prem(?:ises)?)\b")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def estimate_tokens(text: str) -> Tuple[int, str, bool]:
    """Return (tokens, method, exact). Uses tiktoken when importable, otherwise chars/4."""
    try:  # optional dependency, never required
        import tiktoken  # type: ignore
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text)), "tiktoken_cl100k_base_approximation_for_other_providers", False
    except Exception:
        return max(1, math.ceil(len(text) / 4)), "heuristic_chars_div_4", False


# ── intents ─────────────────────────────────────────────────────────────────

_CONCEPT_LEAD = _rx(r"^\s*(?:please\s+)?(?:explain|compare|what|why|describe|define|discuss|research|identify|summari[sz]e)\b")
_CODE_ARTIFACT = _rx(r"```|\b(?:this|my|the following|the below|below|attached|following)\s+(?:\w+\s+){0,2}(?:code|function|script|class|method|snippet|program|query|file|repo(?:sitory)?|pull request)\b|\b(?:write|implement|fix|debug|refactor|generate|create|build|my|our)\b")


_TEXT_OBJECT = _rx(r"\b(?:write|draft|create|compose|generate|produce|prepare|outline|plan)\s+(?:an?\s+|the\s+|some\s+|my\s+|our\s+)?(?:[\w-]+\s+){0,4}?(?:script|shot list|storyboard|outline|screenplay|dialogue|dialog|caption|description|copy|speech|essay|story|poem|article|blog post|email|plan|report|summary)\b")
_MEDIA_OBJECT = _rx(r"\b(?:generate|create|make|produce|draw|render|compose|animate|paint)\s+(?:an?\s+|the\s+|some\s+)?(?:[\w-]+\s+){0,2}?(?:video|clip|animation|image|picture|illustration|logo|poster|song|music|soundtrack|beat|melody|voice-?over|speech|audio)s?\b")


def _score_intents(text: str) -> Dict[str, float]:
    raw: Dict[str, float] = {}
    for name, patterns in INTENT_PATTERNS.items():
        total = 0.0
        for rx, weight in patterns:
            distinct = {m.group(0).lower() for m in rx.finditer(text)}
            total += min(len(distinct), 2) * weight
        if total > 0:
            raw[name] = total
    from app.services.routing_engine import ecosystem as _e
    if _e._BUILD_OBJECT.search(text) and not _MEDIA_OBJECT.search(text):
        for k in ("image_generation", "video_generation", "audio_generation", "music_generation", "image_editing"):
            raw.pop(k, None)             # building an app that handles photos or audio is software, not a request for that medium
    if _e._NEGATED_CODE.search(text):
        for k in ("coding", "debugging", "tooling", "code_review"):
            raw.pop(k, None)
    if _TEXT_OBJECT.search(text) and not _MEDIA_OBJECT.search(text):
        for k in ("image_generation", "video_generation", "audio_generation", "music_generation", "image_editing"):
            raw.pop(k, None)             # "write a script for a video" / "a dialogue between a robot and a gardener": text about a medium, not the medium
    if _CONCEPT_LEAD.search(text) and not _CODE_ARTIFACT.search(text):
        # A conceptual question that merely MENTIONS a language or technology ("compare the research on Python vs Rust", "explain SQL vs NoSQL")
        # is not a request to write or fix code: damp the coding families (documented rule, reported in notes by the caller).
        for k in ("coding", "debugging"):
            if k in raw:
                raw[k] = round(raw[k] * 0.4, 3)
                if raw[k] < 0.8:
                    del raw[k]
    return raw


def _classify_intents(text: str) -> Tuple[List[Intent], float]:
    raw = _score_intents(text)
    if not raw:
        return [Intent(name="qa", score=0.4, registry_tags=list(INTENT_TAGS["qa"]))], 0.35
    # generation intents dominate: they determine modality and hard requirements
    gen = {k: v for k, v in raw.items() if k in GENERATION_REQUIREMENTS or k == "audio_transcription"}
    ordered = sorted(raw.items(), key=lambda kv: (-kv[1], kv[0]))
    code_score = raw.get("coding", 0.0) + raw.get("debugging", 0.0)
    if gen:
        top_gen = max(gen.items(), key=lambda kv: (kv[1], kv[0]))[0]
        if raw[top_gen] <= code_score:
            gen = {}                    # code about a media API ("fix the bug in my text-to-speech script") is still a coding request
    if gen:
        top_gen = max(gen.items(), key=lambda kv: (kv[1], kv[0]))[0]
        ordered = [(top_gen, raw[top_gen])] + [kv for kv in ordered if kv[0] != top_gen]
    top = ordered[0][1]
    # coding verbs like "write a function" must not be double counted as writing
    intents: List[Intent] = []
    for name, score in ordered:
        if score >= 0.45 * top and score >= 0.8:
            intents.append(Intent(name=name, score=round(min(1.0, score / top), 3), registry_tags=list(INTENT_TAGS[name])))
    # Compound requests ("analyse this dataset AND prepare a presentation"): each clause is scored on its own, so a task the strongest
    # clause outvotes is still reported as a secondary intent instead of being discarded.
    if intents and len(text.split()) >= 4:
        clauses = [c for c in re.split(r"\b(?:and then|and also|and|then|plus)\b|[;,]", text, flags=re.I) if len(c.split()) >= 2]
        if len(clauses) > 1:
            have = {i.name for i in intents}
            for clause in clauses:
                craw = {k: v for k, v in _score_intents(clause).items() if k not in have and v >= 1.0 and k not in {"qa", "reasoning"}}
                if craw:
                    name = max(craw.items(), key=lambda kv: (kv[1], kv[0]))[0]
                    intents.append(Intent(name=name, score=round(min(1.0, craw[name] / top), 3), registry_tags=list(INTENT_TAGS[name])))
                    have.add(name)
    # A format request ("... as a Markdown table") modifies a substantive task; it is primary only when it IS the task ("format these records as a table").
    if len(intents) > 1 and intents[0].name == "structured_output":
        task = next((i for i in intents[1:] if i.name not in {"qa", "reasoning"} and i.score >= 0.3), None)
        if task:
            intents = [Intent(name=task.name, score=1.0, registry_tags=task.registry_tags)] + [i for i in intents if i.name != task.name]
    if intents and intents[0].name in {"code_review", "tooling"}:
        intents[0] = Intent(name="coding", score=intents[0].score, registry_tags=list(INTENT_TAGS["coding"]))
    if intents and intents[0].name in {"coding", "debugging"}:
        intents = [i for i in intents if i.name not in {"writing", "reasoning"} or i.score >= 0.9]
    if not intents:
        intents = [Intent(name=ordered[0][0], score=1.0, registry_tags=list(INTENT_TAGS[ordered[0][0]]))]
    second = ordered[1][1] if len(ordered) > 1 else 0.0
    confidence = round(min(0.95, 0.45 + 0.5 * (top - second) / (top + 0.5)), 3)
    return intents[:4], confidence


def _classify_domain(text: str) -> Tuple[str, float]:
    counts = {d: len({m.group(0).lower() for m in rx.finditer(text)}) for d, rx in DOMAIN_PATTERNS.items()}
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    best, n = ranked[0]
    if n < 2:
        # A single hit is accepted for regulated domains, or when it is a specific term that belongs to one domain only.
        if n == 1 and best in {"medical", "legal"}:
            return best, 0.5
        strong = sorted(d for d, rx in DOMAIN_STRONG.items() if rx.search(text))
        if len(strong) == 1:
            return strong[0], 0.45
        if len(strong) > 1 and n == 1 and best in strong:
            return best, 0.4
        return "general", round(0.3 if n == 0 else 0.35, 3)
    runner = ranked[1][1]
    return best, round(min(0.95, 0.5 + 0.45 * (n - runner) / (n + 1)), 3)


# ── requirements / structure ────────────────────────────────────────────────

def _extract_requirements(text: str, tokens: int) -> Tuple[List[Requirement], List[Requirement], Optional[str]]:
    explicit: List[Requirement] = []
    inferred: List[Requirement] = []
    structured: Optional[str] = None

    def add(kind: str, value: str, ev: str) -> None:
        explicit.append(Requirement(kind=kind, value=value, origin="explicit", evidence=ev))

    for m in _LANG_CODE_RX.finditer(text):
        add("programming_language", m.group(1).lower(), "phrase naming a programming language")
    for m in _LANG_HUMAN_RX.finditer(text):
        add("output_language", m.group(1).lower(), "phrase naming a human language")
    for kind, rx in _FORMAT_RXS:
        if rx.search(text):
            add("output_format", kind, f"mentions {kind}")
            structured = structured or kind
    for m in _LENGTH_RX.finditer(text):
        add("length_limit", f"max {m.group(1)} {m.group(2).lower()}", "explicit upper bound")
    for m in _EXACT_LEN_RX.finditer(text):
        add("length_target", f"{m.group(1)} {m.group(2).lower()}", "explicit size")
    if _rx(r"\b(one|a single) sentence\b").search(text):
        add("length_target", "1 sentence", "explicit size")
    if _rx(r"\b(brief(?:ly)?|concise(?:ly)?|short|tl;?dr)\b").search(text):
        add("length_preference", "short", "asks for brevity")
    if _rx(r"\b(detailed|comprehensive|in[- ]depth|thorough|long-form)\b").search(text):
        add("length_preference", "long", "asks for detail")
    if _rx(r"\b(cite|citations?|sources?|references|with links)\b").search(text):
        add("citations", "requested", "mentions sources or citations")
    if _rx(r"\b(accurate|accurately|precise|precisely|verify|double[- ]check|rigorous)\b").search(text):
        add("accuracy", "high", "stresses accuracy")
    if _rx(r"\b(most accurate|highest[- ](?:quality|accuracy)|best (?:possible )?(?:quality|accuracy)|most (?:capable|reliable|powerful)|state[- ]of[- ]the[- ]art|best model)\b").search(text):
        add("accuracy", "highest", "asks for the most accurate / highest-quality option")
    if _rx(r"\b(as (?:quickly|fast) as possible|fastest|lowest latency|asap|right away|immediately)\b").search(text):
        add("latency", "lowest", "asks for the fastest option")
    if _rx(r"\b(cheapest|lowest[- ](?:cost|price)|as cheap(?:ly)? as possible|minimi[sz]e (?:the )?cost|least expensive)\b").search(text):
        add("cost", "lowest", "asks for the cheapest option")
    if _rx(r"\b(quickly|quick|asap|as fast as possible|immediately|right away)\b").search(text):
        add("latency", "low", "asks for speed")
    if _rx(r"\b(cheap(?:est|ly|er)?|low[- ]cost|low[- ]priced|budget|inexpensive|affordabl[ey]|economical(?:ly)?|free)\b").search(text):
        add("cost", "low", "asks for low cost")
    if _CONFIDENTIAL_RX.search(text):
        add("privacy", "restricted", "marks content as confidential/private")
    if _rx(r"\b(latest|today|current(?:ly)?|news|real[- ]time|as of now|this week)\b").search(text):
        inferred.append(Requirement(kind="external_information", value="possibly required", origin="inferred",
                                    evidence="time-sensitive wording; no registry model declares live web access"))
    if tokens > 8000:
        inferred.append(Requirement(kind="long_context", value=f"~{tokens} input tokens", origin="inferred", evidence="input size estimate"))
    return explicit, inferred, structured


_QUESTION_FORM = _rx(r"\?|^\s*(?:please\s+)?(?:what|who|when|where|why|how|which|is|are|can|could|should|do|does|tell me)\b")
# a short imperative that still names something concrete ("python", "invoice", "poem") is not treated as an empty request
_SPECIFIC_TASK_HINT = _rx(r"\b(?:python|java|code|poem|story|essay|email|invoice|recipe|resume|cv|song|image|video|logo|report|plan|table|list)\b")


def _detect_ambiguities(text: str, words: int, has_content_block: bool, intents: List[Intent],
                        explicit: List[Requirement]) -> List[Ambiguity]:
    out: List[Ambiguity] = []
    names = {i.name for i in intents}
    if words < 3 and not has_content_block and not (names & (set(GENERATION_REQUIREMENTS) | {"audio_transcription"})):
        out.append(Ambiguity(kind="too_short", severity="major",
                             message="The request is too short to determine what is being asked.",
                             clarifying_question="What would you like the model to do, and with what input?"))
    elif words <= 8 and not has_content_block and names <= {"qa"} and not _QUESTION_FORM.search(text) and not _SPECIFIC_TASK_HINT.search(text):
        out.append(Ambiguity(kind="unclear_objective", severity="major",
                             message="No concrete task was detected, and the request is not a question, so the system cannot tell what you want done.",
                             clarifying_question="What exactly should the model produce, and from what input?"))
    elif words <= 5 and not has_content_block and names <= {"qa"}:
        out.append(Ambiguity(kind="unclear_objective", severity="minor",
                             message="No clear task was detected; the request is treated as a general question."))
    if not has_content_block and _rx(r"^\s*(?:please\s+)?(fix|debug|explain|summari[sz]e|translate|improve|review|rewrite|proofread|analy[sz]e|edit|make|polish|shorten|expand)\s+(this|that|it|these|the above|the following)\b").search(text) and words < 40:
        out.append(Ambiguity(kind="missing_referent", severity="major",
                             message="The request refers to content (\"this\", \"the following\") that is not included.",
                             clarifying_question="Paste the content you want the model to work on."))
    if not has_content_block and _rx(r"\b(attached|attachment|uploaded|this file|the file|this image|the image|this pdf|the document|this dataset|the dataset)\b").search(text):
        out.append(Ambiguity(kind="missing_attachment", severity="major",
                             message="The request mentions an attachment, but this endpoint accepts text only.",
                             clarifying_question="Paste the relevant text or data into the query."))
    vals = {(r.kind, r.value) for r in explicit}
    if ("length_preference", "short") in vals and ("length_preference", "long") in vals:
        out.append(Ambiguity(kind="contradiction", severity="minor", message="The request asks for both a brief and a detailed answer.",
                             clarifying_question="Should the answer be brief or detailed?"))
    fmts = {r.value for r in explicit if r.kind == "output_format"}
    if len(fmts & {"json", "table", "bullets", "yaml", "csv"}) > 1:
        out.append(Ambiguity(kind="contradiction", severity="minor", message="Several output formats are requested (" + ", ".join(sorted(fmts)) + ").",
                             clarifying_question="Which single output format should be used?"))
    if _rx(r"\bformal\b").search(text) and _rx(r"\b(casual|informal|chatty)\b").search(text):
        out.append(Ambiguity(kind="contradiction", severity="minor", message="Both formal and casual tone are requested."))
    if names & {"writing", "creative", "editing"} and not any(r.kind.startswith("length") for r in explicit) and words >= 3:
        out.append(Ambiguity(kind="unspecified_output", severity="minor", message="No length or audience was specified for the writing task."))
    return out


# ── complexity / risk ───────────────────────────────────────────────────────

def _enumerated_requirements(text: str) -> int:
    """Items in 'with/including/that X, Y and Z' lists: each is an extra requirement the answer must satisfy."""
    best = 0
    for m in re.finditer(r"\b(?:with|including|includes|covering|featuring|plus|supporting|that (?:has|handles|supports))\b([^.?!\n]{3,200})", text, re.I):
        parts = [p for p in _ENUM_SPLIT.split(m.group(1)) if p and p.strip()]
        best = max(best, len(parts))
    return best


def _assess_complexity(text: str, intents: List[Intent], tokens: int, out_tokens: int, structured: Optional[str],
                       domain: str = "general", risk_score: float = 0.0) -> ComplexityAssessment:
    primary = intents[0].name
    numbered = len(re.findall(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+\S", text))
    verbs = len({m.group(0).lower() for m in _ACTION_VERBS.finditer(text)})
    enum_items = _enumerated_requirements(text)
    subtasks = min(1.0, max(numbered, verbs - 1, enum_items - 1, 0) / 4.0)
    constraints = min(1.0, len(_CONSTRAINT_MARKERS.findall(text)) / 6.0)
    strong = len({m.group(0).lower() for m in _STRONG_REASONING_CUES.finditer(text)})
    base = {"math": 0.45, "architecture": 0.45, "reasoning": 0.3, "debugging": 0.25, "planning": 0.2, "research": 0.25, "coding": 0.1}.get(primary, 0.0)
    reasoning = min(1.0, base + 0.25 * len(_REASONING_CUES.findall(text)) + 0.15 * strong)
    tech_terms = len({m.group(0).lower() for m in _TECH_TERMS.finditer(text)})
    technical = min(1.0, tech_terms / 3.0)
    context = min(1.0, tokens / 6000.0)
    breadth = min(1.0, (len(intents) - 1) / 3.0)
    output = min(1.0, out_tokens / 2000.0)
    struct = 1.0 if structured in {"json", "yaml", "csv", "table"} else 0.0
    markers = len({m.group(0).lower() for m in _DIFFICULTY_MARKERS.finditer(text)})
    difficulty = min(1.0, 0.45 * markers)
    precision = min(1.0, (0.5 if primary in {"math", "coding", "debugging", "data_analysis", "extraction"} else 0.0) + 0.3 * len(_PRECISION_MARKERS.findall(text)))
    specificity = _REGULATED.get(domain, 0.0)
    consequence = min(1.0, risk_score)
    comps = {"subtasks": subtasks, "constraints": constraints, "reasoning_depth": reasoning, "technical_depth": technical,
             "context_size": context, "intent_breadth": breadth, "output_demand": output, "structured_output": struct,
             "difficulty_markers": difficulty, "precision": precision, "domain_specificity": specificity, "consequence": consequence}
    score = round(sum(COMPLEXITY_WEIGHTS[k] * v for k, v in comps.items()), 4)

    def band_of(x: float) -> str:
        for name, hi in COMPLEXITY_BANDS:
            if x < hi:
                return name
        return "highly_complex"
    cat = band_of(score)
    order = ["simple", "moderate", "complex", "highly_complex"]
    adjustments: List[str] = []

    def floor(band: str, why: str) -> None:
        nonlocal cat
        if order.index(band) > order.index(cat):
            adjustments.append(f"raised to {band}: {why}")
            cat = band
    # Floors: a short request can be very hard. These rules encode that explicitly rather than hiding it in a weight.
    proofs = len(_PROOF_CUES.findall(text))
    if primary == "math" and proofs:
        floor("highly_complex" if strong >= 3 else "complex", f"a proof/derivation is requested ({strong} strong reasoning cue(s))")
    if markers >= 2:
        floor("complex", "the request itself describes the task as hard/advanced/rigorous")
    elif markers == 1 and primary == "math":
        floor("moderate", "a mathematical task is flagged as hard")
    if primary in {"coding", "architecture", "debugging"} and enum_items >= 3:
        floor("complex" if (tech_terms >= 1 or markers) else "moderate", f"{enum_items} enumerated requirements" + (" with technical depth" if tech_terms else ""))
    if primary in {"coding", "architecture"} and tech_terms >= 2 and strong >= 1:
        floor("complex", "several advanced technical terms combined with a formal reasoning requirement")
    if primary == "architecture":
        floor("complex", "system design requires weighing several interacting constraints")
    if domain in {"medical", "legal", "finance"} and primary in {"reasoning", "research", "planning"}:
        floor("complex", f"regulated domain ({domain}) where an error has material consequences")
    elif domain in {"medical", "legal", "finance"} and risk_score >= 0.5:
        floor("moderate", f"regulated domain ({domain}) with sensitive content")
    if primary == "research":
        floor("complex", "research requires gathering and weighing several sources")
    if primary == "debugging" and ("```" in text or tokens > 150):
        floor("moderate", "debugging requires reading supplied code or logs")
    if primary == "data_analysis" and (("\n" in text and tokens > 60) or "```" in text):
        floor("moderate", "analysis over supplied data")
    if primary == "planning" and (_rx(r"\b\d+[- ](?:day|week|month)s?\b").search(text) or enum_items >= 3):
        floor("moderate", "a multi-period plan has several dependent parts")
    if primary == "writing" and constraints >= 0.3 and len(text.split()) >= 8:
        floor("moderate", "a formal writing task with explicit constraints")
    if primary == "coding" and "```" in text and verbs >= 2:
        floor("moderate", "a change request over supplied code")
    return ComplexityAssessment(
        score=score, category=cat, components={k: round(v, 3) for k, v in comps.items()}, weights=dict(COMPLEXITY_WEIGHTS), adjustments=adjustments,
        methodology="Weighted sum of twelve bounded features (sub-tasks, constraints, reasoning depth, technical depth, context size, intent breadth, output demand, "
                    "structured output, stated difficulty, required precision, domain specificity, consequence of error). Bands: <0.15 simple, <0.30 moderate, <0.48 complex. "
                    "Explicit floor rules (listed under adjustments) can raise a band for short but demanding requests. Ambiguity is excluded. "
                    "Heuristic indicator; not validated against measured difficulty.")


def assess_risk(text: str) -> RiskAssessment:
    inds: List[RiskIndicator] = []
    creds = 0
    for rx, _kind in _SECRET_RXS:
        creds += len(rx.findall(text))
    if creds:
        inds.append(RiskIndicator(category="credentials", level="high", count=creds, note="Possible credentials or secrets"))
    pii_high = len(_SSN_RX.findall(text)) + len(_AADHAAR_RX.findall(text))
    for m in _CARD_RX.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            pii_high += 1
    if pii_high:
        inds.append(RiskIndicator(category="government_or_payment_identifiers", level="high", count=pii_high, note="Possible identification or card numbers"))
    pii_mod = len(_EMAIL_RX.findall(text)) + len(_PHONE_RX.findall(text))
    if pii_mod:
        inds.append(RiskIndicator(category="personal_contact_data", level="moderate", count=pii_mod, note="Email addresses or phone numbers"))
    for cat, rx, note in (("financial", _FIN_RX, "Financial subject matter"), ("medical", _MED_RX, "Health-related subject matter"),
                          ("legal", _LEGAL_RX, "Legal subject matter"), ("security", _SECURITY_RX, "Security-sensitive subject matter"),
                          ("confidential_marking", _CONFIDENTIAL_RX, "Content marked confidential or private")):
        n = len(rx.findall(text))
        if n:
            inds.append(RiskIndicator(category=cat, level="moderate", count=n, note=note))
    vals = {"high": 0.9, "moderate": 0.55, "low": 0.25}
    score = 0.0
    if inds:
        score = min(1.0, max(vals[i.level] for i in inds) + 0.05 * (len(inds) - 1))
    sens = "none" if not inds else ("high" if any(i.level == "high" for i in inds) else "moderate")
    return RiskAssessment(
        sensitivity=sens, score=round(score, 3), indicators=inds, contains_credentials=creds > 0,
        recommends_strict_privacy=sens in {"high"} or any(i.category == "confidential_marking" for i in inds),
        execution_blocked=creds > 0,
        execution_block_reason="Credentials or secrets appear to be present in the prompt; remove them before running a model." if creds else None)


def _expected_output_tokens(intent: str, complexity_hint: float, explicit: List[Requirement]) -> Tuple[int, str]:
    for r in explicit:
        m = re.match(r"(?:max )?(\d+) (words|sentences|characters|tokens|bullets|lines|paragraphs|slides)", r.value)
        if m and r.kind in {"length_limit", "length_target"}:
            n, unit = int(m.group(1)), m.group(2)
            per = {"words": 1.4, "sentences": 28, "characters": 0.25, "tokens": 1, "bullets": 25, "lines": 14, "paragraphs": 120, "slides": 90}[unit]
            return max(16, int(n * per)), f"explicit_{unit}_limit"
    base = {"qa": 250, "reasoning": 600, "math": 500, "coding": 700, "debugging": 600, "architecture": 900, "writing": 600, "creative": 700,
            "editing": 400, "summarization": 300, "translation": 400, "data_analysis": 700, "research": 900, "extraction": 300,
            "planning": 700, "classification": 120, "education": 700}.get(intent, 400)
    return min(4000, int(base * (1 + complexity_hint))), "default_by_intent_and_complexity"


_ENTITY_RXS: List[Tuple[str, "re.Pattern"]] = [
    ("programming_language", _rx(r"\b(python|javascript|typescript|java|c\+\+|c#|rust|golang|sql|bash|php|ruby|kotlin|swift|matlab)\b")),
    ("framework", _rx(r"\b(fastapi|django|flask|react|vue|angular|node\.?js|spring|pandas|numpy|pytorch|tensorflow)\b")),
    ("file_format", _rx(r"\b(csv|json|yaml|xml|pdf|xlsx?|docx?|pptx?|png|jpe?g|svg|mp3|wav|mp4|html|markdown)\b")),
    ("instrument", _rx(r"\b(piano|guitar|violin|cello|drums?|saxophone|flute|orchestra|synth(?:esi[sz]er)?|strings|bass)\b(?=[^.?!\n]*\b(?:music|song|score|soundtrack|beat|melody|compos\w+|instrumental|track)\b)|(?<=\bwith )(?:piano|guitar|violin|strings)\b")),
    ("human_language", _rx(r"\b(spanish|french|german|hindi|japanese|chinese|korean|italian|portuguese|arabic|russian)\b")),
    ("quantity", _rx(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)[- ](slides?|pages?|words?|sentences?|paragraphs?|weeks?|days?|seconds?|minutes?|bullets?|steps?)\b")),
    ("artifact", _rx(r"\b(logo|poster|dashboard|presentation|pitch deck|report|website|prototype|diagram|soundtrack|song|chart|literature review|unit tests?)\b")),
]
_ACTION_RX = _rx(r"\b(generate|create|make|draw|design|render|compose|write|draft|build|fix|debug|explain|summari[sz]e|translate|analy[sz]e|compare|transcribe|convert|edit|refactor|review|prove|calculate|research|identify|prepare|implement|plan)\b")


def _extract_keywords(text: str, intents: List[Intent], category, features: List[Dict[str, object]]) -> List[str]:
    """Phrases that actually fired a rule for the detected intents (not a generic noun list). Order: action verbs, intent triggers, feature terms."""
    seen: List[str] = []

    def add(term: str) -> None:
        t = re.sub(r"\s+", " ", term.strip().lower())
        if 2 <= len(t) <= 40 and t not in seen and not any(t == x for x in seen):
            seen.append(t)

    for m in _ACTION_RX.finditer(text):
        add(m.group(1))
    for it in intents[:3]:
        for rx, _w in INTENT_PATTERNS.get(it.name, []):
            for m in rx.finditer(text):
                grp = [g for g in m.groups() if g] if m.groups() else []
                add(grp[-1] if grp else m.group(0))
    for f in features[:6]:
        add(str(f["feature"]).replace("_", " "))
    return seen[:14]


def _extract_entities(text: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for kind, rx in _ENTITY_RXS:
        for m in rx.finditer(text):
            val = re.sub(r"\s+", " ", m.group(0).strip().lower())
            if {"type": kind, "value": val} not in out:
                out.append({"type": kind, "value": val})
    return out[:16]


# Intent -> approved-pool category. A generation intent fixes the category so the two detectors can never disagree about what is being made.
INTENT_CATEGORY: Dict[str, str] = {
    "music_generation": "music_voice", "audio_generation": "music_voice", "image_generation": "image", "image_editing": "image",
    "video_generation": "video", "presentation": "document_design", "design": "document_design",
}
# Intent -> the feature(s) that DEFINE the requested artefact. Any one of those the query actually triggered becomes a hard eligibility requirement:
# a slide tool is needed for a presentation, an editing-capable tool for photo editing. Eligibility only; the ER-PCR score formula is untouched.
INTENT_CORE_FEATURES: Dict[str, Tuple[str, ...]] = {
    "presentation": ("slides",), "design": ("ui_design", "web_app", "social_graphic"), "image_editing": ("image_edit",),
    "audio_transcription": ("transcription",), "audio_generation": ("text_to_speech",),
}
_OUTPUT_MODALITY: Dict[str, str] = {
    "image_generation": "image", "image_editing": "image", "video_generation": "video", "audio_generation": "audio", "music_generation": "audio",
    "presentation": "presentation", "design": "design", "coding": "code", "debugging": "code", "architecture": "text",
}


# ── spelling tolerance ──────────────────────────────────────────────────────
# Conservative: only tokens of 6+ letters, matched against a closed list of task-defining words are corrected, only for tokens that are not themselves in
# the list, and only at Damerau-Levenshtein distance 1 (a transposition, a missing, an extra or a wrong letter). Shorter words are never touched,
# so ordinary words ("plant", "crate") cannot be rewritten into task words. The original text is always kept; the corrected text is reported.
_TYPO_VOCAB = (
    "generate", "create", "compose", "presentation", "function", "python", "javascript", "typescript", "summarize", "summarise", "translate",
    "analyse", "analyze", "diagram", "dashboard", "website", "prototype", "illustration", "soundtrack", "instrumental", "transcribe", "composition",
    "photograph", "document", "research", "literature", "dataset", "algorithm", "debugging", "refactor", "wireframe", "animation", "narration",
)


def _damerau1(a: str, b: str) -> bool:
    """True when a and b differ by exactly one insertion, deletion, substitution or adjacent transposition."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1:]


def normalize_spelling(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    fixes: List[Tuple[str, str]] = []
    vocab = set(_TYPO_VOCAB)

    def fix(m: "re.Match") -> str:
        w = m.group(0)
        lw = w.lower()
        if len(lw) < 6 or lw in vocab:
            return w
        for v in _TYPO_VOCAB:
            if len(v) >= 6 and lw[0] == v[0] and _damerau1(lw, v):
                fixes.append((w, v))
                return v if w.islower() else v.capitalize()
        return w

    return re.sub(r"[A-Za-z]{6,}", fix, text), fixes


_GENERATIVE_OR_TECH = {"image_generation", "image_editing", "video_generation", "audio_generation", "music_generation", "presentation", "design", "coding", "debugging",
                       "tooling", "code_review", "architecture", "video_analysis", "image_analysis", "audio_transcription"}


def _adapt_intents(category: str, intents: List[Intent], text: str) -> List[Intent]:
    """The ensemble overruled the phrase rules' category, so the intent list must describe the same request (the caps, modalities and eligibility derive from it)."""
    names = [i.name for i in intents]

    def one(name: str) -> List[Intent]:
        rest = [i for i in intents if i.name != name and i.name not in _GENERATIVE_OR_TECH]
        return [Intent(name=name, score=1.0, registry_tags=list(INTENT_TAGS[name]))] + rest[:2]

    low = text.lower()
    if category == "image":
        return one("image_editing" if re.search(r"\b(?:edit|retouch|remove|replace|upscale|colori[sz]e|change)\b", low) else "image_generation")
    if category == "video":
        return one("video_generation")
    if category == "music_voice":
        if re.search(r"\b(?:transcri\w+|speech[- ]to[- ]text|into text|to text)\b", low):
            return one("audio_transcription")
        if re.search(r"\b(?:voice|speech|narrat\w+|read|aloud|dub\w*|speak|say)\b", low) and not re.search(r"\b(?:song|music|tune|beat|track|melody|sing|jingle|soundtrack|lullaby)\b", low):
            return one("audio_generation")
        return one("music_generation")
    if category == "document_design":
        return one("presentation" if re.search(r"\b(?:slides?|deck|presentation|talk|keynote)\b", low) else "design")
    if category == "coding":
        return one("debugging" if "debugging" in names else "coding") if "coding" not in names else intents
    if category == "api_models":
        return one("qa")
    # conversational: drop a generative or technical primary the ensemble disagreed with
    kept = [i for i in intents if i.name not in _GENERATIVE_OR_TECH]
    return kept or [Intent(name="qa", score=0.6, registry_tags=list(INTENT_TAGS["qa"]))]


# ── public API ───────────────────────────────────────────────────────────────

def analyze(query: str, task_type_hint: Optional[str] = None) -> QueryProfileV2:
    from app.services.query_hints import TASK_TYPE_HINTS  # local import: avoids cycle with legacy shim
    if not isinstance(query, str) or not query.strip():
        raise ValueError("A non-empty query is required for analysis.")
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("Query exceeds the 50,000-character analysis limit.")
    text = query.strip()
    original_text = text
    text, spelling_fixes = normalize_spelling(text)
    has_block = "```" in text or bool(re.search(r"(?m)^\s*>", text)) or len(text.split("\n")) > 6 or len(text.split()) > 60
    words = len(text.split())

    intents, intent_conf = _classify_intents(text)
    rule_intent_names = {i.name for i in intents}          # what the phrase rules themselves found, before any learned voter adjusts the intents
    hint_applied: Optional[str] = None
    if task_type_hint:
        hint = task_type_hint.strip().lower()
        if hint not in TASK_TYPE_HINTS:
            raise ValueError(f"Unsupported task category: {task_type_hint}")
        forced = TASK_TYPE_TO_INTENT.get(hint, "qa")
        if forced == "audio_generation" and any(i.name == "music_generation" for i in intents):
            forced = "music_generation"          # "Audio / music" selected and the wording says music: keep the more specific intent
        rest = [i for i in intents if i.name != forced]
        intents = [Intent(name=forced, score=1.0, registry_tags=list(INTENT_TAGS[forced]))] + rest[:3]
        hint_applied, intent_conf = hint, 0.95
    votes: Optional[Dict[str, Any]] = None
    forced_category: Optional[str] = None
    if not hint_applied:
        from app.services.routing_engine import ecosystem as _eco
        rule_scores_all = _eco.rule_scores(text)[0]
        veto = ["image", "video", "music_voice"] if (_eco._TEXT_OBJECT.search(text) and not _eco._MEDIA_OBJECT.search(text)) else []
        if (_eco._CONCEPT_LEAD.search(text) and not _eco._CODE_ARTIFACT.search(text)) or _eco._NEGATED_CODE.search(text):
            veto = veto + ["coding"]            # "explain a deadlock" is a concept question for an assistant; attached code or a verb like fix/write would lift this
        veto = veto or None
        votes = ensemble_mod.decide(text, rule_scores_all, exclude=veto)
        rules_top = max(rule_scores_all, key=lambda c: (rule_scores_all[c], -_eco.CATEGORY_PRIORITY.index(c))) if max(rule_scores_all.values()) > 0 else None
        # An explicit imperative that the phrase rules matched strongly ("... and prepare a presentation", "create a logo") stands against the learned voters; they may
        # overrule the rules where the rules are weak or silent, or where the request is a question or a concept lead ("how does a text to speech system work?").
        explicit_imperative = rules_top is not None and rule_scores_all[rules_top] >= 3.0 and not (_CONCEPT_LEAD.search(text) or "?" in text)
        baseline = rules_top or "conversational"          # with no rule signal the default category is already conversational: agreeing with it changes nothing
        if votes["category"] != baseline and votes["override_ok"] and not explicit_imperative and words >= 3:    # one or two words are too short for a learned vote to be trusted
            forced_category = votes["category"]
            intents = _adapt_intents(forced_category, intents, text)
            intent_conf = votes["probability"]
    primary = intents[0].name
    domain, dom_conf = _classify_domain(text)
    in_tokens, tok_method, exact = estimate_tokens(text)
    explicit, inferred, structured = _extract_requirements(text, in_tokens)
    cx_hint = min(1.0, words / 200.0)
    out_tokens, out_basis = _expected_output_tokens(primary, cx_hint, explicit)
    risk = assess_risk(text)
    complexity = _assess_complexity(text, intents, in_tokens, out_tokens, structured, domain, risk.score)
    out_tokens, out_basis = _expected_output_tokens(primary, complexity.score, explicit)
    ambiguities = _detect_ambiguities(text, words, has_block, [i for i in intents if i.name in rule_intent_names] or intents, explicit)
    from app.services.routing_engine import audience as audience_mod
    aud = audience_mod.assess(text)
    if aud.ambiguous:
        ambiguities.append(Ambiguity(kind="intent_category", severity="major",
                                     message="It is unclear whether you want an AI assistant to use directly or a model/API to integrate into a project. "
                                             "Conversational AI models are shown; Developer & API models are not mixed in.",
                                     clarifying_question=aud.clarifying_question))

    caps: List[str] = []
    modalities = ["text"]
    for it in intents:
        if it.name in GENERATION_REQUIREMENTS:
            if primary not in GENERATION_REQUIREMENTS or it.name != primary:
                continue                # a media task mentioned inside another request, or a second medium, is a topic: only the PRIMARY medium is a hard requirement
            c, m = GENERATION_REQUIREMENTS[it.name]
            caps += [x for x in c if x not in caps]
            modalities = list(m)
        elif it.name == "image_analysis":
            modalities = ["text", "image"]
        elif it.name == "video_analysis":
            modalities = ["text", "video"]
        elif it.name == "audio_transcription":
            modalities = ["audio"]
    if "embedding" in aud.required_model_types and "embedding" not in caps:
        caps.append("embedding")
    # coding is a requirement on the model only when the model itself must write code ("a model for a coding assistant"); a chatbot project that merely
    # needs an API is not asking for a coding model
    if aud.kind == "developer" and "coding" not in caps and (primary in {"coding", "debugging", "architecture"} or re.search(
            r"\b(?:coding|code|programming)\s+(?:assistants?|models?|agents?|copilots?|generation|tools?)\b|\bfor (?:coding|programming)\b", text, re.I)):
        caps.append("coding")
    if complexity.category == "simple" and primary == "math":
        reasoning_req = "light"          # arithmetic or a one-step problem does not need a reasoning model
    elif primary in {"math", "debugging", "architecture"} or complexity.category == "highly_complex":
        reasoning_req = "deep"
    elif complexity.category == "complex" or primary in {"reasoning", "data_analysis", "research"}:
        reasoning_req = "moderate"
    elif complexity.category == "simple" and primary in {"qa", "classification", "extraction", "translation", "editing"}:
        reasoning_req = "none"
    else:
        reasoning_req = "light"
    if any(r.kind == "external_information" for r in inferred):
        pass

    notes: List[str] = []
    if intent_conf < 0.4:
        notes.append("No strong task signal; defaulted to a general question.")
    if len(intents) > 1:
        notes.append("Several task signals were detected; the strongest is primary.")
    if tok_method.startswith("heuristic"):
        notes.append("Token counts are estimates (characters ÷ 4), not exact tokenizer output.")
    task_tags = list(INTENT_TAGS[primary])
    if complexity.category == "simple" and primary in {"math", "reasoning", "coding"}:
        # A one-step arithmetic, explanation or short-program request (a loop, a small function) is within any capable general model's
        # ability; do not demand a specialist tag. Anything with tests, constraints, concurrency or other difficulty markers is raised out of
        # "simple" by the complexity floors and keeps the specialist requirement.
        task_tags += [t for t in ("qa", "general") if t not in task_tags]
        notes_extra = "Simple task: general-purpose models are accepted as a task fit as well as specialists."
    else:
        notes_extra = ""
    from app.services.routing_engine import ecosystem as ecosystem_mod
    intent_category = INTENT_CATEGORY.get(primary) if intents[0].score >= 0.99 and not hint_applied else None
    category = ecosystem_mod.resolve(text, hint_applied, audience_ambiguous=aud.ambiguous, intent_category=intent_category, forced_category=forced_category,
                                     forced_reason="learned_ensemble: " + (votes["agreement"] if votes else ""))
    if not hint_applied:
        core = INTENT_CORE_FEATURES.get(primary, ())
        if category.category == "document_design":
            core = tuple(dict.fromkeys(core + ("slides", "ui_design", "web_app", "social_graphic")))     # the artefact-defining features of this category
        category.required_features = [f["feature"] for f in category.features if f["feature"] in core]  # type: ignore[index]
    medium_category = INTENT_CATEGORY.get(primary)
    if medium_category and medium_category != category.category and not hint_applied:
        # e.g. "an Instagram poster with my brand kit": the wording is image-like but the request resolves to Documents & Design. The category is the gate;
        # a medium requirement from the intent would contradict it, so it is not kept as a hard capability.
        caps = [c for c in caps if c not in GENERATION_REQUIREMENTS.get(primary, ([], []))[0]]
        notes.append(f"The request reads like {primary.replace('_', ' ')} but resolves to {category.label}; the category decides eligibility.")
    if category.hint_conflict:
        ambiguities.append(Ambiguity(kind="hint_conflict", severity="minor",
                                     message=f"You selected a task type that routes to {category.label}, but the wording reads like {ecosystem_mod.CATEGORY_LABELS[category.hint_conflict]}. "
                                             f"Your selection is used; choose Auto-detect to follow the wording instead."))
    elif category.ambiguous and category.runner_up and not aud.ambiguous:
        ambiguities.append(Ambiguity(kind="category_overlap", severity="minor",
                                     message=f"The request fits {category.label} and also {ecosystem_mod.CATEGORY_LABELS[category.runner_up]}; "
                                             f"{category.label} is used and the other category's best match is not mixed in."))
    if votes is not None:
        chosen_p = votes["probabilities"].get(category.category, 0.0)
        if votes["clarify"] or chosen_p < ensemble_mod.config()[votes["configuration"]]["clarify_below"]:
            ambiguities.append(Ambiguity(kind="unclear_task_type", severity="major",
                                         message=f"The wording does not make clear what kind of result you want: the three readings of it disagree and none is confident enough ({chosen_p:.0%} for {category.label}).",
                                         clarifying_question="Do you want a written answer, code, an image, a video, music or voice, a slide deck or design, or help choosing a model or API?"))
        elif votes["agreement"].startswith("1 of") and chosen_p < 0.7 and not hint_applied:
            ambiguities.append(Ambiguity(kind="readings_differ", severity="minor", message=f"Only one of the ways of reading your request points to {category.label} ({votes['agreement']}); check it is what you meant."))
    major = any(a.severity == "major" for a in ambiguities)
    # With the ensemble, the confidence IS the calibrated combined probability of the chosen category; otherwise the rule-margin heuristic remains.
    base_conf = votes["probabilities"].get(category.category, intent_conf) if votes is not None else intent_conf
    class_conf = round(min(base_conf * 0.6, 0.45) if major else base_conf, 3)       # a request that must be clarified is never reported as confidently understood
    keywords = _extract_keywords(text, intents, category, category.features)
    if spelling_fixes:
        notes.append("Possible spelling mistakes were read as: " + ", ".join(f"{a} → {b}" for a, b in spelling_fixes) + ".")
    return QueryProfileV2(
        normalized_query=text if spelling_fixes else None,
        keywords=keywords, entities=_extract_entities(text), output_modality=[_OUTPUT_MODALITY.get(primary, "text")], category_votes=votes,
        classification_method=("explicit_user_hint" if hint_applied else
                               ("three-voter ensemble (phrase rules, learned classifier" + (", semantic layer" if votes and votes["configuration"] == "with_semantic" else "") + "); clarification when uncertain" if votes else
                                "hybrid_rules: phrase rules, then category signals; clarification when ambiguous")),
        classification_confidence=class_conf,
        original_query=query, primary_intent=primary, secondary_intents=intents[1:], intents=intents,
        task_type=INTENT_TASK_TYPE[primary], task_tags=task_tags, domain=domain, domain_confidence=dom_conf,
        complexity=complexity, required_capabilities=caps, required_modalities=modalities,
        tokens=TokenEstimate(input_tokens=in_tokens, output_tokens=out_tokens, method=tok_method, exact=exact, output_basis=out_basis),
        reasoning_requirement=reasoning_req, structured_output=structured, explicit_requirements=explicit,
        inferred_requirements=inferred, ambiguities=ambiguities, needs_clarification=any(a.severity == "major" for a in ambiguities),
        risk=risk, audience=aud, category=category, confidence={"intent": intent_conf, "domain": dom_conf}, user_hint_applied=hint_applied, notes=notes + ([notes_extra] if notes_extra else []))
