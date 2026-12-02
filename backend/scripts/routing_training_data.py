"""Training examples for the learned routing classifier (category of the request among the seven approved categories).

Authored by hand for this project (templates x slots plus free-text paraphrases); NOT scraped and NOT copied from the held-out test set
(tests/data/heldout_prompts.jsonl) or from the Route Query gallery. build() asserts there is no exact overlap with the held-out set.
The hard cases are deliberate: a topic ABOUT a medium is conversational ("explain how diffusion works"); negation ("no code, just explain");
a problem described by its symptom is coding; a request to BUILD an app that handles images is coding, not image generation.
Run:  python scripts/routing_training_data.py        (writes app/data/routing_examples.jsonl)
"""
import json
import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

SUBJECTS = ["a lighthouse in a storm", "a red fox in the snow", "my grandmother's kitchen", "a robot learning to paint", "a night market in Tokyo", "a mountain lake at sunrise",
            "a dragon asleep on a pile of gold", "two kids flying a kite", "a spaceship over a desert", "a bakery on a rainy street", "an old library full of candles",
            "a coffee shop called Bean There", "a sleepy village in the Alps", "a stubborn donkey", "a city built on clouds", "a tiny turtle crossing a road",
            "a jazz band in a cellar", "a surfer at golden hour", "a garden on the moon", "a steam train in the mountains"]
TOPICS = ["photosynthesis", "inflation", "the French Revolution", "black holes", "how vaccines work", "the stock market", "climate change", "blockchain", "the water cycle",
          "machine learning", "the Roman Empire", "supply and demand", "quantum computing", "how airplanes fly", "the immune system", "electric cars", "compound interest"]


def conv():
    out = []
    # concepts, including topics ABOUT media or code
    for t in TOPICS:
        out += [f"Explain {t} in simple terms", f"What is {t} and why does it matter?", f"Can you teach me the basics of {t}?", f"Give me a short summary of {t}"]
    for m in ["image generation models like diffusion", "how text to speech systems work", "how video compression works", "how streaming music services recommend songs", "how photo editing filters work",
              "the history of cinema", "how neural networks learn", "what makes a good presentation", "how a compiler turns code into machine code", "how databases store data",
              "the difference between an API and a library", "how GPUs render graphics", "music theory basics like scales and chords", "how autotune works",
              "how voice assistants understand speech", "what a photographer does", "how animation studios make films", "how recommendation algorithms work"]:
        out += [f"Explain {m}", f"How does {m} work?", f"I'm curious about {m}", f"Teach me {m}"]
    out += [
        "Don't write any code, just explain the idea", "No code please, I only want a conceptual explanation of recursion", "Without showing code, describe how hashing works",
        "Write a poem about autumn rain", "Write a short story about a lighthouse keeper and a stray cat", "Write a haiku about coffee", "Compose a limerick about my cat",
        "Write lyrics for a ballad about leaving home", "Write a rap about recycling", "Write a funny toast for my brother's wedding", "Write a eulogy for my grandfather",
        "Draft an email asking my manager for a day off", "Help me write a cover letter for a marketing job", "Write a polite message telling my landlord the heater is broken",
        "Write a LinkedIn post about my promotion", "Draft a thank you note to my teacher", "Write a product description for a reusable bottle", "Give me ten names for a bakery",
        "What should I name my puppy?", "Suggest names for a skincare brand", "Brainstorm ideas for a birthday party", "Give me gift ideas for a coworker",
        "Summarize this article in three bullet points", "Summarise the plot of Hamlet", "Translate this sentence into French", "Translate 'good morning' into Japanese",
        "What is 15% of 2400?", "Solve 3x + 5 = 20", "Prove that the square root of 3 is irrational", "What is the derivative of x squared times sine x?",
        "Is it better to rent or buy a house?", "Should I take a job offer with lower pay but better growth?", "How do I deal with a difficult coworker?", "Any tips for a job interview tomorrow?",
        "Plan a four day trip to Jaipur", "Create a study plan for my exams", "Make a weekly meal plan for two people", "Compare PostgreSQL and MongoDB for a small app",
        "Compare the main approaches to retrieval augmented generation", "Research the latest findings on intermittent fasting", "Review my essay for grammar mistakes",
        "Check whether my argument holds up", "Rewrite this paragraph so it sounds more confident", "Which is healthier, brown rice or quinoa?", "Who painted the Mona Lisa?",
        "What is the capital of Canada?", "Why is the sky blue?", "When did the Berlin Wall fall?", "Format these records as a Markdown table", "Return this as JSON with name and age fields",
        "Analyse these monthly sales figures and point out anomalies", "What does this contract clause mean in plain English?", "Describe a video game I could build as a student project",
        "Describe a day in the life of a film editor", "Tell me about the career of a session musician", "What are good habits for sleeping better?", "Roast my startup idea",
        "Tell me a joke about programmers", "Which database should I use for a hobby project?", "What are the side effects of ibuprofen?", "Help me decide between two universities",
        "Explain what an API is to a ten year old", "Why do cats purr?", "Give feedback on my business plan", "Write a speech for my retirement party",
        "Make a 6 month roadmap for launching a mobile app startup", "Plan a launch strategy for my new product", "Create a roadmap for learning machine learning in a year", "Draft a go to market plan for a bakery",
        "Outline a content calendar for my blog", "Break my capstone project into weekly milestones", "Plan the agenda for a team offsite", "Design a scalable microservices architecture for a ride sharing platform and justify the trade offs",
        "Design a fault tolerant order processing pipeline and explain the architecture", "Describe how you would architect a real time notification system", "Design a distributed cache and discuss consistency",
        "I need the most accurate answer to a hard maths olympiad problem", "Which model reasons best about difficult proofs?", "Use the cheapest option to classify these sentiments",
        # data analysis, charts, research, reports and documents are TEXT/analysis work for an assistant (the gap that made the learned voters guess by surface similarity)
        "Analyse this CSV file and tell me what stands out", "Analyze this dataset and identify anomalies", "Look at these numbers and explain the trend", "Calculate the correlation between these two variables",
        "What does this spreadsheet of sales data tell us?", "Summarize the key statistics in this table", "Which month had the highest revenue in this data?", "Clean up this messy dataset and describe the issues",
        "Generate a chart from these values", "Make a bar chart of my monthly expenses", "Create a pie chart showing how I spend my money", "Plot these numbers and describe the pattern", "Which chart type suits five regions over two years?",
        "Summarize these research papers", "Compare these research papers and list their limitations", "Prepare a literature review on transformer efficiency", "Identify gaps in the existing research on federated learning",
        "Summarize the main findings of this study", "Write an abstract for my paper", "Give me a critical review of this paper's methods", "Explain the methodology section of this article",
        "Draft a technical report on our load test results", "Write a project proposal for a mobile app", "Draft a memo announcing the new office policy", "Write the introduction of my thesis", "Write a case study about a retail company",
        "Draft a business plan outline for a food truck", "Write meeting minutes from these notes", "Write a white paper section on data privacy", "Create a project status report from these bullet points",
        "Extract the dates and amounts from this invoice text", "Turn these notes into clean bullet points", "Classify these reviews by sentiment", "Convert this paragraph into a table of key facts",
        "Statistically compare these two groups", "Is this result statistically significant?", "Explain what a p-value means for my experiment", "Interpret this regression output",
        "What does this error rate tell us about the model?", "Evaluate the pros and cons of these three designs", "Estimate how many piano tuners work in a city of two million", "Fermi estimate the number of coffee shops in London",
        "Help me think through a hard decision about moving abroad", "Critique my startup idea", "Debate both sides of nuclear power", "Explain this legal clause in plain language", "What are the arguments for and against a four day work week?",
        "Write a bedtime story about a sleepy dragon", "List the pros and cons of remote work", "Help me prepare questions for a podcast guest", "Outline an essay on climate policy",
    ]
    return out


def coding():
    out = []
    langs = ["Python", "JavaScript", "TypeScript", "Go", "Rust", "Java", "C++", "SQL", "Bash", "Kotlin", "C#", "PHP"]
    tasks = ["parses a CSV file", "reverses a linked list", "removes duplicates from a list", "validates an email address", "implements binary search", "debounces another function",
             "reads a JSON config", "counts word frequencies in a file", "merges two sorted arrays", "retries a failing HTTP request", "implements an LRU cache", "converts temperatures"]
    for i, t in enumerate(tasks):                                  # deterministic: no hash(), so the file is identical on every run
        for j, frame in enumerate(["Write a {l} function that {t}", "Implement something in {l} that {t}", "Can you code a {l} script that {t}?"]):
            out.append(frame.format(l=langs[(i * 3 + j) % len(langs)], t=t))
    out += [
        "Write a small command line tool that renames files in a folder", "Build a REST endpoint that returns the ten latest orders as JSON", "Create a script that backs up my database every night",
        "Write a bash script to clean old log files", "Write a regex that matches phone numbers", "Write unit tests for this class", "Refactor this function to be more readable",
        "Review my pull request for bugs", "Convert this loop into a list comprehension", "Explain what this function does and find any bugs in it",
        "My script crashes with a TypeError", "I get a NullPointerException on line 42", "I keep getting 'cannot read property of undefined' in my React app", "ImportError: no module named requests",
        "Why does my Flask route return a 404 even though the URL looks right?", "The login page returns a 500 error after I changed the database password",
        "The page freezes whenever I click the submit button", "My app is so slow when many users log in at once", "Why is this SQL query taking minutes on a big table?",
        "My tests pass locally but fail in CI", "The build fails with a missing dependency error", "I get a CORS error when my frontend calls my API",
        "Find the race condition in this multithreaded code", "Why does my program deadlock?", "There is a memory leak in my Node server", "My Docker container keeps restarting",
        "My code works but I want it to run faster", "How do I make my server handle more requests per second?", "Optimize this query with an index", "How do I center a div in CSS?",
        "Style this button with Tailwind so it looks modern", "Fix the layout of my HTML page on mobile", "How do I undo my last git commit?", "Resolve this git merge conflict",
        "Set up a GitHub Actions workflow that runs my tests", "Write a Dockerfile for my Django app", "Write a Kubernetes deployment yaml for my service", "Write a SQL query for the top five customers by revenue",
        "Design a database schema for a library system", "Create a Python script that scrapes headlines from a website", "Write a Rust program that counts the lines in a file",
        "Create an app that lets users upload photos and tags them automatically", "Build a web app where people can post recipes and rate them", "Make a chatbot that answers questions from a PDF using an LLM API",
        "Write a function to resize images with Pillow", "Write code that converts text to speech using a library", "Write a script that transcribes audio files with a speech to text library",
        "Implement a trie in Java", "Write quicksort in C", "Implement dijkstra's algorithm", "Write a function to check if a string is a palindrome", "Write a Python decorator that times a function",
        "Explain this stack trace and tell me how to fix it", "What does this error message mean: segmentation fault", "Add authentication to my Express API", "Write a React hook for debouncing input",
        "Write a Go program that streams a large CSV to JSON", "Create a cron job script that emails me a report", "Write a GraphQL schema for a blog", "Fix the off by one error in this loop",
        "Convert this JavaScript to TypeScript", "Port this Python script to Go", "Add type hints to this module", "Write a migration to add a column to the users table",
        "Why is my Python list index out of range?", "My for loop never ends", "My function returns None instead of the value", "Why does this async function print before the await finishes?",
    ]
    return out


def image():
    out = []
    for s in SUBJECTS:
        out += [f"Generate an image of {s}", f"Draw {s}", f"Create an illustration of {s}", f"I need a picture of {s}", f"Make me artwork of {s} in watercolour style",
                f"Can you make an image of {s}?", f"Render {s}, highly detailed, digital painting", f"Show me what {s} would look like as concept art"]
    out += [
        "Create a minimalist logo for a bakery", "Design a logo for my startup called Nimbus", "Make a poster for a jazz night with readable text", "Draw a cartoon avatar of me with glasses",
        "I need a profile picture of a friendly robot", "Remove the background from this photo", "Remove the people from the background of my holiday photo", "Retouch this portrait and smooth the skin",
        "Edit this photograph to look like a vintage film still", "Upscale this low resolution photo", "Colourize this old black and white picture", "Change the sky in this photo to a sunset",
        "Make a vintage travel poster of Lisbon", "Create banner art for my gaming stream", "Design a sticker of a smiling cactus", "Sketch a tattoo design of a mountain and a moon",
        "Create a book cover for a mystery novel", "Generate a wallpaper of a neon city", "Make a thumbnail for my cooking video", "Generate pictures for my blog post about hiking",
        "Generate a photorealistic product photo of a steel bottle on a wooden table", "Create anime style character art of a knight", "Paint a watercolour of a village in the rain",
        "Visualize what a dragon sleeping on gold would look like", "Picture an underwater library with glowing fish", "Imagine a floating island and draw it", "Create concept art for a fantasy game",
        "Make a pixel art sprite of a wizard", "Create an icon set for a weather app", "Make a children's book illustration of a shy dragon", "Generate a movie poster for a sci-fi thriller",
        "Create a mascot for our football club", "Draw a map of an imaginary kingdom", "Design a t-shirt graphic with a retro sunset", "Make an album cover with a neon palm tree",
    ]
    return out


def video():
    out = []
    for s in SUBJECTS:
        out += [f"Generate a video of {s}", f"Make a short clip of {s}", f"Create a cinematic video of {s}", f"Animate {s}", f"Show me a clip of {s}",
                f"I want a 10 second video of {s}", f"Produce a slow motion video of {s}", f"Create an animated scene of {s} with ambient sound"]
    out += [
        "Make an animated intro for my YouTube channel", "Create a 15 second advert for my coffee brand", "Generate a time-lapse of a flower blooming", "Create a drone shot flying over a rainforest",
        "Bring this still photo of a waterfall to life as a looping clip", "Animate a logo reveal with sparks and a glow", "Make a stop-motion style clip of a paper airplane",
        "Generate a social media reel of a sneaker drop", "Create a trailer for my fantasy game", "Make a 3 minute animated explainer for kids about volcanoes",
        "Produce a product demo video with smooth camera motion", "Make a short film scene of two astronauts on Mars", "Turn this photo of my dog into a short video",
        "Generate a looping animated background for my website", "Create a motion graphics title sequence", "Make a lyric video style animation", "Generate b-roll of a busy city street",
        "Make a cartoon animation of a cat chasing a mouse", "Create a video ad for a smart water bottle", "Generate a clip of ocean waves at sunset", "Make a video from my script about password safety",
        "Create a talking avatar video that presents my product", "Make a cinematic trailer for a wedding", "Produce a vertical video for TikTok about cooking pasta",
    ]
    return out


def music():
    out = []
    moods = ["upbeat", "calm", "epic", "sad", "dreamy", "energetic", "jazzy", "lo-fi", "orchestral", "acoustic"]
    for m in moods:
        out += [f"Compose a {m} song about summer", f"Make a {m} instrumental for studying", f"Generate {m} background music for my video", f"I need a {m} track for my demo",
                f"Write me a {m} tune with a catchy chorus", f"Create a {m} beat"]
    out += [
        "Make a theme song for my podcast", "Compose a lullaby for my baby", "Sing me a song about my cat", "Sing happy birthday with a female voice", "Generate a jazz piano piece for a rainy evening",
        "Compose an epic orchestral cue for a boss fight", "Write a pop song with lyrics and vocals about a road trip", "Make a jingle for my bakery", "Create a soundtrack for my short film",
        "I want something to listen to while I work, original, no lyrics", "I need relaxing background audio for a meditation app", "Generate ambient sounds for sleeping",
        "Turn my humming into a full song", "Make a remix of this melody in a house style", "Create a ringtone with a marimba",
        "Convert this text to speech", "Read this paragraph aloud in a calm British voice", "Generate a voice-over narration for my product demo", "Narrate my story in a warm storyteller voice",
        "A deep movie trailer voice saying in a world without wifi", "Give me a natural sounding voice for my podcast intro", "Clone my voice so I can narrate my audiobook",
        "Turn this recording of my lecture into text", "Transcribe this audio of a meeting", "Convert this voice note to text", "Add subtitles by transcribing the speech in this clip",
        "Dub this video into Spanish with natural voices", "Create an AI voice agent that answers phone calls in real time", "Make my text sound like a news anchor reading it",
        "Generate a robot voice for my game character", "Create a voice that speaks Hindi with a friendly tone", "Translate this speech and speak it in French",
    ]
    return out


def docs():
    out = []
    subj = ["my final-year project", "our quarterly results", "a product launch", "renewable energy", "climate policy", "my startup", "a school science fair", "our marketing plan", "a team offsite", "a research paper"]
    for s in subj:
        out += [f"Create a ten-slide presentation about {s}", f"Make a pitch deck for {s}", f"Turn my notes on {s} into a slide deck", f"Put together a talk about {s} with slides",
                f"Design a slide deck outline for {s}", f"I need something presentable for the board about {s}"]
    out += [
        "Mock up a mobile app screen for tracking water intake", "Design a dashboard for tracking weekly sales", "Create a wireframe for a banking app", "Design a UI for a recipe app",
        "Build a landing page for my yoga studio", "Build a simple website for my photography portfolio", "Create a website prototype for a bookstore", "Make a no-code web app for tracking workouts",
        "Make a one page flyer for our bake sale with our brand colours", "Lay out a brochure for a local museum", "Create an infographic about the benefits of sleep",
        "Draw a flowchart of our customer onboarding process", "Generate a system architecture diagram for a ride sharing app", "Make an org chart for our company", "Create a mind map of my thesis topics",
        "Design a clean resume template in two columns", "Create a branded Instagram poster with my brand kit", "Make social media graphics for our product launch", "Design a menu for my cafe",
        "Create a business card design", "Make a newsletter template", "Design a figma style design system for my app", "Prototype a checkout flow", "Turn this outline into a polished report layout",
        "Create a Google Docs style proposal document with sections", "Make a one pager for investors", "Design a poster for our science fair", "Create a certificate template",
    ]
    return out


def api():
    out = []
    for what in ["open-source LLMs", "Llama models", "embedding models", "a chatbot", "long documents", "a coding assistant", "a startup product", "a classroom project", "image captioning", "summarization at scale"]:
        out += [f"Which hosted API is the cheapest for {what}?", f"Which provider should I use to run {what}?", f"I need an LLM API with a free tier for {what}", f"Recommend a platform to deploy {what}"]
    out += [
        "I want to host my own fine-tuned model, where should I run it?", "What's a good embedding model for searching my company's documents?", "Which model is best for semantic search in my app?",
        "Is there one service that lets me call lots of different AI models with a single key?", "I want one API to switch between many models", "Where can I download and test open-weight models quickly?",
        "Which platform has the fastest inference for open models?", "Recommend a provider for running models privately inside my own cloud", "Suggest a service to deploy an open-source model behind my own endpoint",
        "I'm building a chatbot and need an LLM API I can call from Python", "Which model API handles very long context for my product?", "Which inference API has the lowest latency?",
        "What is a good hub to find and fine-tune open models?", "Which provider offers a private model endpoint for my team?", "I need a reranker model for my search pipeline",
        "Which vector database friendly embedding model should I pick?", "Where can I run open-source models for free?", "Which API gives access to Claude, GPT and Gemini together?",
        "I want to self host an open-source model, which one and where?", "Help me choose an inference provider for my startup's app", "Cheapest way to call a strong LLM from my backend?",
        "Which model hub has the most open-weight models?", "I need an enterprise grade API with data privacy for my product's LLM calls", "What's the best low latency LLM API for a voice agent?",
    ]
    return out


def gallery():
    """The app's own 'Try an example' prompts (frontend/src/utils/routeExamples.ts), labelled by the gallery section they sit in. They are the queries users will actually click,
    so they must route correctly; this makes them IN-SAMPLE, which is why the held-out and validation sets (not these) are the measure of generalisation."""
    import re
    src = (BACKEND.parent / "frontend" / "src" / "utils" / "routeExamples.ts").read_text()
    out = []
    for part in re.split(r"\n  \{\n    id: '", src)[1:]:
        cid = part.split("'")[0]
        for m in re.finditer(r"text:\s*'((?:[^'\\]|\\.)*)'", part):
            q = m.group(1).replace("\\'", "'")
            low = q.lower()
            if cid in {"coding", "debugging"} or (cid == "analysis" and "sql" in low):
                cat = "coding"
            elif cid == "multimodal":
                cat = ("document_design" if re.search(r"slide|infographic", low) else "video" if re.search(r"video concept|product video", low) else
                       "image" if re.search(r"illustration|logo", low) else "conversational")
            else:
                cat = "conversational"
            out.append((cat, q))
    return out


def build():
    random.seed(7)
    data = [("conversational", q) for q in conv()] + [("coding", q) for q in coding()] + [("image", q) for q in image()] + [("video", q) for q in video()] + \
           [("music_voice", q) for q in music()] + [("document_design", q) for q in docs()] + [("api_models", q) for q in api()] + gallery()
    seen, uniq = set(), []
    for c, q in data:
        k = q.strip().lower()
        if k not in seen:
            seen.add(k)
            uniq.append((c, q.strip()))
    held = [json.loads(l)["query"].strip().lower() for l in open(BACKEND / "tests" / "data" / "heldout_prompts.jsonl")]

    def toks(q: str) -> set:
        return set(q.lower().replace("?", " ").replace(",", " ").replace(".", " ").split())

    held_t = [toks(h) for h in held]
    kept, dropped = [], []
    for c, q in uniq:
        t = toks(q)
        if q.lower() in held or any(len(t & h) / max(1, len(t | h)) >= 0.6 for h in held_t):
            dropped.append(q)                    # an exact or near duplicate of a held-out prompt is never trained on
        else:
            kept.append((c, q))
    uniq = kept
    print(f"dropped {len(dropped)} training prompts that equal or nearly equal a held-out prompt")
    out = BACKEND / "app" / "data" / "routing_examples.jsonl"
    out.write_text("\n".join(json.dumps({"category": c, "query": q}) for c, q in uniq) + "\n")
    from collections import Counter
    print("examples", len(uniq), dict(Counter(c for c, _ in uniq)))
    return 0


if __name__ == "__main__":
    sys.exit(build())
