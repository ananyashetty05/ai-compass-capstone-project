"""Labelled routing scenarios shared by the production-path benchmark and the test suite (>= 10 per approved category).

Each scenario names what a person asking it wants, NOT which product should win: the labels are the approved category the request belongs to and the primary
intents that are acceptable readings. Constraints are real request fields. No scenario hard-codes a winner.
"""
from typing import Any, Dict, List

CONV, IMG, VID, MUS, DOC, API, COD = "conversational", "image", "video", "music_voice", "document_design", "api_models", "coding"


def S(cat: str, q: str, intents, **constraints) -> Dict[str, Any]:
    return {"category": cat, "query": q, "intents": set(intents), "constraints": constraints}


SCENARIOS: List[Dict[str, Any]] = [
    # ── conversational ──
    S(CONV, "What is the capital of Australia?", {"qa"}),
    S(CONV, "Explain how the Krebs cycle produces ATP and why oxygen matters.", {"reasoning", "education"}),
    S(CONV, "Write a poem about the first rain after a long summer.", {"creative"}),
    S(CONV, "Suggest a name for a new line of vegan skincare.", {"naming"}),
    S(CONV, "Research and compare retrieval-augmented generation with long-context prompting.", {"research"}),
    S(CONV, "Summarize this report on rural broadband access in five bullet points:\n" + "Broadband coverage grew in many districts while cost remained a barrier. " * 30, {"summarization"}),
    S(CONV, "Return these records as a Markdown table: Ana 31 Pune, Ben 25 Delhi, Caro 40 Goa.", {"structured_output"}),
    S(CONV, "Prove that the sum of two odd integers is even.", {"math"}),
    S(CONV, "What are common side effects of ibuprofen and when should someone see a doctor?", {"qa"}, privacy_requirement="strict"),
    S(CONV, "Translate 'the meeting starts at nine' into Spanish.", {"translation"}),
    S(CONV, "Analyse these monthly sales numbers and point out anomalies: 120, 135, 128, 410, 131.", {"data_analysis"}),
    # ── coding ──
    S(COD, "Write a Python function that removes duplicates from a list while keeping order.", {"coding"}),
    S(COD, "Write a SQL query that returns the top three products by revenue for each month.", {"coding"}),
    S(COD, "My script crashes with TypeError: unsupported operand type(s) for +: 'int' and 'str'. Debug it.", {"debugging", "coding"}),
    S(COD, "Review my pull request for security problems and readability.", {"coding"}),
    S(COD, "Find the race condition in this Python code where two threads increment a shared counter.", {"debugging"}),
    S(COD, "Implement an LRU cache in Go with O(1) get and put and unit tests.", {"coding"}),
    S(COD, "Refactor this function to remove duplication:\n```python\ndef f(a):\n    return a+1\n```", {"coding"}),
    S(COD, "Explain why this SQL query is slow when the table has ten million rows.", {"debugging", "coding"}),
    S(COD, "Write unit tests for a shopping cart class.", {"coding"}),
    S(COD, "Write a Python function that debounces another function.", {"coding"}, max_cost=0.5),
    S(COD, "Write a small command-line tool in Rust that counts words in a file.", {"coding"}),
    # ── image ──
    S(IMG, "Generate an image of a lighthouse at dawn.", {"image_generation"}),
    S(IMG, "Create a minimalist logo for a bakery called Crumb.", {"image_generation"}),
    S(IMG, "Draw a watercolour of a mountain village in the rain.", {"image_generation"}),
    S(IMG, "Make an anime style portrait of a knight.", {"image_generation"}),
    S(IMG, "Edit this photograph to remove the background.", {"image_editing", "image_generation"}),
    S(IMG, "Generate a photorealistic product photo of a steel water bottle on a wooden table.", {"image_generation"}),
    S(IMG, "Create concept art of a floating city above the clouds.", {"image_generation"}),
    S(IMG, "Generate a poster with readable text that says OPEN MIC NIGHT.", {"image_generation"}),
    S(IMG, "Design a sticker of a smiling cactus.", {"image_generation"}),
    S(IMG, "Create an illustration for a children's book about a shy dragon.", {"image_generation"}),
    # ── video ──
    S(VID, "Generate a product advertisement video for a smart water bottle.", {"video_generation"}),
    S(VID, "Create a cinematic video concept of a city at night.", {"video_generation"}),
    S(VID, "Make a short animated clip of a rocket launch.", {"video_generation"}),
    S(VID, "Generate a 10 second video of ocean waves at sunset.", {"video_generation"}),
    S(VID, "Create a slow-motion video of a coffee pour.", {"video_generation"}),
    S(VID, "Animate a photo of my dog into a short video.", {"video_generation"}),
    S(VID, "Generate a social media reel about a new sneaker drop.", {"video_generation"}),
    S(VID, "Create a trailer-style video for a fantasy game.", {"video_generation"}),
    S(VID, "Make a drone-shot style video of a mountain road.", {"video_generation"}),
    S(VID, "Generate a video of a paper boat sailing down a stream.", {"video_generation"}),
    # ── music and voice ──
    S(MUS, "Compose a song with vocals about summer.", {"music_generation"}),
    S(MUS, "Generate an instrumental soundtrack for a study session.", {"music_generation"}),
    S(MUS, "Make a lo-fi beat.", {"music_generation"}),
    S(MUS, "Create background music with piano and strings.", {"music_generation"}),
    S(MUS, "Convert this text to speech in a natural voice.", {"audio_generation"}),
    S(MUS, "Transcribe this audio recording of a meeting.", {"audio_transcription"}),
    S(MUS, "Generate a voice-over narration for my product demo.", {"audio_generation"}),
    S(MUS, "Sing a happy birthday song with a female voice.", {"music_generation"}),
    S(MUS, "Compose a lullaby for my baby.", {"music_generation"}),
    S(MUS, "Create a voice agent that answers customer calls in real time.", {"audio_generation", "qa", "coding"}),
    # ── documents, slides and design ──
    S(DOC, "Create a ten-slide presentation for my final-year project.", {"presentation"}),
    S(DOC, "Make a pitch deck for my startup.", {"presentation"}),
    S(DOC, "Design a dashboard for tracking weekly sales.", {"design"}),
    S(DOC, "Create a website prototype for a bookstore.", {"design"}),
    S(DOC, "Generate a system architecture diagram for a ride-sharing app.", {"design"}),
    S(DOC, "Build me a landing page for my bakery.", {"design"}),
    S(DOC, "Create a wireframe for a mobile banking app.", {"design"}),
    S(DOC, "Create an Instagram poster with my brand kit.", {"image_generation", "design"}),
    S(DOC, "Design a slide deck outline for a quarterly business review.", {"presentation"}),
    S(DOC, "Make a no-code web app for tracking gym workouts.", {"design", "coding"}),
    # ── API and inference ──
    S(API, "Which free LLM API should I use for my chatbot project?", {"qa"}),
    S(API, "I need an open-source model I can self-host and fine-tune.", {"qa", "coding"}),
    S(API, "I'm building an app and want one API to switch between many models.", {"qa", "coding"}),
    S(API, "Suggest an embedding model for semantic search in my college project.", {"qa"}),
    S(API, "Which inference API has the lowest latency for open-weight models?", {"qa"}),
    S(API, "I want to run open-source models through an API for my startup's chatbot.", {"qa", "coding"}),
    S(API, "Recommend a model hub where I can find and fine-tune open models.", {"qa"}),
    S(API, "Which provider lets me deploy a private model endpoint for my team?", {"qa"}),
    S(API, "I need a long-context model API for processing contracts in my app.", {"qa", "coding"}),
    S(API, "Suggest a cheap LLM API I can call from my Python backend.", {"qa", "coding"}),
]
