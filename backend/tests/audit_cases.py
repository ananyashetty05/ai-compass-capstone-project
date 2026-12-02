"""Independent labelled queries for the routing audit.

Labels were written from the task descriptions in the audit brief (what a person asking this would want), NOT from the classifier's rules.
Each case: (query, expected_category, expected_intents). ``expected_intents`` is the set of acceptable primary intents; the category is one of the
approved ecosystem categories. Ambiguous cases live in AMBIGUOUS and are only required to be *flagged*, never silently routed.
"""
from typing import List, Set, Tuple

Case = Tuple[str, str, Set[str]]

CONV, IMG, VID, MUS, DOC, API, COD = "conversational", "image", "video", "music_voice", "document_design", "api_models", "coding"

CASES: List[Case] = [
    # A basic
    ("What is the capital of France?", CONV, {"qa"}),
    ("Explain photosynthesis.", CONV, {"reasoning", "education", "qa"}),
    ("Summarize this article: Energy storage costs fell sharply across several markets in the last year as battery supply expanded.", CONV, {"summarization"}),
    ("Translate this paragraph into French: The meeting starts at nine.", CONV, {"translation"}),
    ("Who painted the Mona Lisa?", CONV, {"qa"}),
    ("Tell me a fun fact about octopuses.", CONV, {"qa"}),
    # B coding
    ("Write a Python function that parses CSV files.", COD, {"coding"}),
    ("Generate a REST API in FastAPI.", COD, {"coding"}),
    ("Explain this Python code:\n```python\nfor i in range(3): print(i)\n```", COD, {"coding", "reasoning"}),
    ("My script crashes with a TypeError.", COD, {"debugging", "coding"}),
    ("Refactor this function to remove duplication:\n```python\ndef f(a):\n    return a+1\n```", COD, {"coding"}),
    ("Write unit tests for this class.", COD, {"coding"}),
    ("Help me debug this Python error.", COD, {"debugging", "coding"}),
    ("fix my Python code", COD, {"coding", "debugging"}),
    ("Why does my JavaScript promise never resolve?", COD, {"debugging", "coding"}),
    ("Write a SQL query that returns the top five customers by revenue.", COD, {"coding"}),
    ("Review my pull request for security problems.", COD, {"coding"}),
    # C reasoning
    ("Prove that the sum of two even numbers is even.", CONV, {"math"}),
    ("Compare distributed consensus algorithms.", CONV, {"reasoning", "research", "architecture"}),
    ("Explain the trade-offs between SQL and NoSQL.", CONV, {"reasoning"}),
    ("Solve x^2 - 5x + 6 = 0.", CONV, {"math"}),
    ("Why is the sky blue?", CONV, {"reasoning", "qa", "education"}),
    # D data
    ("Analyse this CSV file.", CONV, {"data_analysis"}),
    ("Identify anomalies in this dataset.", CONV, {"data_analysis"}),
    ("Generate a chart from these values: 3, 5, 9, 12.", CONV, {"data_analysis"}),
    ("Calculate the correlation between these variables.", CONV, {"data_analysis", "math"}),
    ("analyse this CSV", CONV, {"data_analysis"}),
    # E research
    ("Compare RAG architectures.", CONV, {"research", "reasoning", "architecture"}),
    ("Summarize these research papers.", CONV, {"summarization", "research"}),
    ("Identify limitations in existing approaches to federated learning.", CONV, {"research", "reasoning"}),
    ("Prepare a literature review on transformer efficiency.", CONV, {"research"}),
    ("compare these research papers", CONV, {"research"}),
    ("Research and compare the latest approaches to retrieval-augmented generation.", CONV, {"research"}),
    ("Compare the latest research on retrieval-augmented generation.", CONV, {"research"}),
    # F image
    ("Generate an image of a lighthouse at dawn.", IMG, {"image_generation"}),
    ("Create a minimalist logo.", IMG, {"image_generation"}),
    ("draw a logo", IMG, {"image_generation"}),
    ("Edit this photograph to remove the background.", IMG, {"image_editing", "image_generation"}),
    ("Paint a watercolour of a mountain village.", IMG, {"image_generation"}),
    ("Make an anime style portrait of a knight.", IMG, {"image_generation"}),
    # G video
    ("Generate a product advertisement video.", VID, {"video_generation"}),
    ("Create a cinematic video concept of a city at night.", VID, {"video_generation"}),
    ("Make a short animated clip of a rocket launch.", VID, {"video_generation"}),
    # H music and voice
    ("music composition", MUS, {"music_generation"}),
    ("Compose a song about space exploration.", MUS, {"music_generation"}),
    ("Generate an instrumental soundtrack.", MUS, {"music_generation"}),
    ("make a beat", MUS, {"music_generation"}),
    ("Create background music with piano and strings.", MUS, {"music_generation"}),
    ("Make a cinematic background score with piano and strings.", MUS, {"music_generation"}),
    ("Write a lo-fi track for studying.", MUS, {"music_generation"}),
    ("Convert this text to speech.", MUS, {"audio_generation"}),
    ("Transcribe this audio.", MUS, {"audio_transcription"}),
    ("Generate a voice-over narration for my product demo.", MUS, {"audio_generation"}),
    # I documents and design
    ("Create a ten-slide presentation.", DOC, {"presentation"}),
    ("Create a presentation for my final-year project.", DOC, {"presentation"}),
    ("create a pitch deck", DOC, {"presentation"}),
    ("Design a dashboard.", DOC, {"design"}),
    ("Create a website prototype.", DOC, {"design"}),
    ("Generate a system architecture diagram.", DOC, {"design"}),
    ("Draft a technical report.", CONV, {"writing"}),
    ("Create a wireframe for a mobile banking app.", DOC, {"design"}),
    # developer / API audience
    ("Which free LLM API should I use for my chatbot project?", API, {"qa"}),
    ("I need an open-source model I can self-host and fine-tune.", API, {"qa", "coding"}),
    # coding: language mention inside a non-coding request stays non-coding
    ("Compare the research on Python versus Rust for scientific computing.", CONV, {"research", "reasoning"}),
]

# genuinely ambiguous: the system must say so (needs_clarification) rather than choose silently
AMBIGUOUS: List[str] = ["Fix this.", "Make it better.", "Help me with my project.", "Python.", "Music.", "help"]

# multiple intents: (query, primary category, a secondary intent that must be reported)
MULTI: List[Tuple[str, str, str]] = [
    ("Create an image and write a description.", IMG, "writing"),
    ("Analyse this dataset and prepare a presentation.", DOC, "data_analysis"),
]

# spelling mistakes: evaluated and reported separately (the classifier has no spell correction, so the target is documented, not asserted at 95%)
TYPOS: List[Case] = [
    ("Wirte a pyhton function that parses CSV files", COD, {"coding"}),
    ("genarate an imge of a lighthouse at dawn", IMG, {"image_generation"}),
    ("compse a song about space", MUS, {"music_generation"}),
    ("crate a presentaton for my project", DOC, {"presentation"}),
]
