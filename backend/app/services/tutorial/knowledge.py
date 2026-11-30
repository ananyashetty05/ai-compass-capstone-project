"""Guidance per CAPABILITY FAMILY. Nothing here names a model: a family's text is used only when the selected model's own record lists a tag in it.

Each family: label; plain (what it lets a beginner do); good_for; tip (plain-language advice); technique (compact advice for experienced users);
example (a prompt template); distinctive (worth naming as what sets a model apart).
The advice is general prompting practice for that kind of work. It is not a statement about how a particular model behaves.
"""
from __future__ import annotations

from typing import Dict, NamedTuple, Optional


class Family(NamedTuple):
    label: str
    plain: str
    good_for: str
    tip: str
    technique: str
    example: Optional[str] = None
    distinctive: bool = True


F: Dict[str, Family] = {
    "general": Family("General assistance", "Answer questions and help with everyday tasks in ordinary language.", "everyday questions and mixed tasks",
                      "Say what you want to end up with, not only the topic.", "State the goal, constraints and output shape in the first message.",
                      "I need to [goal]. Here is the background: [details]. Please give me [the result you want], in [format].", False),
    "writing": Family("Writing", "Draft, rewrite and improve text such as emails or essays.", "drafting and editing text",
                      "Say who will read it and what tone you want.", "Specify audience, tone, length and what must not change.",
                      "Rewrite the text below for [audience] in a [tone] tone, under [number] words. Keep the facts unchanged:\n[paste text]", False),
    "text": Family("Text generation", "Write text in response to your instructions.", "producing text from instructions",
                   "Give one clear instruction and an example of what good looks like.", "Give explicit instructions, one exemplar and a required output format.",
                   "Write [what] for [who]. Match this example's style: [paste a short example].", False),
    "reasoning": Family("Reasoning and analysis", "Work through problems that need several steps.", "multi-step problems and comparisons",
                        "Give the whole problem, and ask it to state its assumptions.", "Supply all givens; ask for assumptions, the answer and a check you can verify independently.",
                        "Here is the full problem: [problem]. List your assumptions, give the answer, then show how I can check it.", False),
    "math": Family("Mathematics", "Help with calculations and mathematical problems.", "maths problems",
                   "Type the exact problem and check the final number yourself.", "Give exact statements and notation; verify results independently.",
                   "Solve: [problem]. Show the key steps and verify the result a second way."),
    "coding": Family("Coding", "Write, explain and fix computer code.", "writing, explaining and debugging code",
                     "Paste the relevant code, the exact error message and what you expected to happen.", "Provide minimal relevant code, exact errors, versions, constraints and acceptance tests; ask for a diff.",
                     "Language: [language and version]. Code:\n[paste code]\nError:\n[paste error]\nExpected behaviour: [what should happen]. Fix it and explain the cause briefly."),
    "ide": Family("In-editor assistance", "Help inside a code editor, including suggestions as you type.", "working inside your code editor",
                  "Keep the related files open and write a short comment saying what you want next.", "Steer completions with signatures, types, comments and relevant open files; review every suggestion."),
    "agent": Family("Multi-step agent work", "Carry out a task made of several steps.", "delegating multi-step tasks",
                    "Describe what 'finished' means, and review each change before accepting it.", "Define done-criteria, allowed scope and checks to run; keep work in version control and review diffs.",
                    "Task: [task]. Only change [scope]. It is done when [test or check] passes. Show me your plan before changing anything."),
    "multi_file": Family("Work across a codebase", "Understand and change several files in a project.", "changes that span several files",
                         "Name the files or folders involved if you know them.", "Name entry points and invariants; ask for a change plan listing affected files first."),
    "terminal": Family("Terminal use", "Work from the command line.", "command-line workflows",
                       "Read every command before you allow it to run.", "Review commands before execution; run in a sandbox or a clean branch."),
    "code_review": Family("Code review", "Review code changes and point out problems.", "reviewing changes before merging",
                          "Say what the change is meant to do.", "Give the intent and risk areas; ask for findings ranked by severity with line references.",
                          "This change should [intent]. Review it for bugs first, then risks. Rank findings by severity:\n[paste diff]"),
    "security": Family("Security scanning", "Look for security weaknesses in code.", "checking code for security issues",
                       "Treat findings as leads to check, not proof.", "Triage findings manually; absence of findings is not assurance."),
    "cloud": Family("Cloud development", "Help with cloud services.", "cloud development",
                    "Say which cloud service and region you are using.", "State service, region, runtime and IAM constraints; never paste credentials."),
    "research": Family("Research", "Help investigate a topic and organise what you find.", "investigating a topic",
                       "State your exact question and what sources you trust.", "Fix scope, date range, source criteria and output structure; require uncertainty to be marked.",
                       "Research question: [question]. Scope: [limits]. Structure the answer as [headings]. Mark anything uncertain."),
    "citations": Family("Cited answers", "Show sources alongside answers.", "answers you need to trace to sources",
                        "Open the cited sources and confirm they say what the answer says.", "Open and verify each citation; require claim-level attribution."),
    "live_info": Family("Current information", "Draw on recent information.", "questions about recent events",
                        "Ask for dates, and check important facts at the source.", "Ask for publication dates and primary sources; verify time-sensitive claims."),
    "summarization": Family("Summarising", "Shorten long material into key points.", "summarising material",
                            "Say how long the summary should be and what you care about most.", "Set length, audience and what must be preserved; ask it to separate quotes from inference.",
                            "Summarise the text below in [number] bullet points for [audience]. Keep all dates and figures:\n[paste text]", False),
    "documents": Family("Documents and long inputs", "Work with files or long documents.", "questions about long documents",
                        "Attach or paste the document, then ask a specific question about it.", "Reference sections explicitly; ask for quoted support from the supplied document."),
    "multimodal": Family("More than text", "Accept some inputs other than typed text. Check which kinds on the provider's page.", "tasks involving more than plain text",
                         "Check which file types are accepted before relying on them.", "Confirm accepted modalities and limits with the provider before building around them."),
    "vision": Family("Image understanding", "Look at an image you provide and answer questions about it.", "questions about images",
                     "Upload a clear image and ask about something specific in it.", "Send legible, adequately sized images; ask targeted questions and verify read text and numbers.",
                     "[Attach image] What does this show? Focus on [part]. If something is unreadable, say so."),
    "video_in": Family("Video understanding", "Take video as input and answer questions about it.", "questions about video",
                       "Say which moment or aspect of the video you care about.", "Reference timestamps; check length and format limits."),
    "audio_in": Family("Audio input", "Accept audio as input.", "tasks that start from audio", "Use a clear recording.", "Check formats, duration limits and sample rate."),
    "voice_chat": Family("Voice conversation", "Let you talk instead of typing, where the provider offers it.", "talking instead of typing",
                         "Speak in short, complete requests and check what it understood.", "Confirm transcription of names and numbers."),
    "tts": Family("Text to speech", "Turn written text into spoken audio.", "creating spoken audio from text",
                  "Give the exact words to be spoken. Spell out unusual names and numbers the way they should sound.",
                  "Supply final text in the target language's script; normalise numbers, dates and names; audition on a short sample first.",
                  "Text to speak (exactly as written):\n[your text]"),
    "stt": Family("Speech to text", "Turn spoken audio into written text.", "transcribing recordings",
                  "Use a clear recording with little background noise, say which language is spoken, then proofread names and numbers.",
                  "Pass a language hint where supported; use clean audio; evaluate word error rate on your own samples."),
    "speech_translation": Family("Speech translation", "Take speech in one language and give the meaning in another.", "translating spoken audio",
                                 "Say which language is spoken and which you want, then have someone check important parts.",
                                 "Fix source and target languages; check which direction and output (text or audio) is supported; validate with a bilingual reviewer."),
    "translation": Family("Translation", "Translate text from one language to another.", "translating text",
                          "Name both languages and the tone you want. Ask a fluent speaker to check anything important.",
                          "Set source and target explicitly, supply a glossary and register; spot-check with back-translation and a fluent reviewer."),
    "languages": Family("Multiple languages", "Work in languages besides English. Check that your language is listed.", "multilingual work",
                        "Say which language you want.", "Verify your specific language is supported for this exact task."),
    "voice_clone": Family("Voice cloning", "Create speech in a chosen voice.", "custom voices",
                          "Only clone a voice when you have the speaker's permission.", "Obtain documented consent; check the provider's cloning rules."),
    "dubbing": Family("Dubbing", "Re-voice audio or video in another language.", "dubbing content", "Check timing and meaning before publishing.", "Review timing, terminology and speaker assignment."),
    "voice_agent": Family("Live voice agents", "Power spoken conversations that respond quickly.", "real-time voice applications",
                          "Test with the kind of speech your users will actually use.", "Measure latency and interruption handling in your own conditions."),
    "music": Family("Music generation", "Create music from a description.", "creating music",
                    "Describe genre, mood, instruments, tempo and whether you want vocals.", "Specify genre, mood, instrumentation, tempo, structure and vocal/instrumental; check usage rights.",
                    "A [genre] track, [mood], with [instruments], [tempo] tempo, [vocals or instrumental], about [topic]."),
    "image_gen": Family("Image generation", "Create pictures from a written description.", "creating images",
                        "Describe the subject, setting, style, lighting and framing.", "Order: subject, setting, composition, lighting, style, aspect; iterate one variable at a time.",
                        "[Subject] in [setting], [style] style, [lighting], [camera angle or framing]."),
    "image_edit": Family("Image editing", "Change an existing picture by describing the change.", "editing images",
                         "Say what to change and what must stay the same.", "State the edit and the invariants; make one change per pass."),
    "text_in_image": Family("Text inside images", "Put readable words into a picture.", "posters, logos and labels with words",
                            "Put the exact words in quotation marks and check the spelling in the result.", "Quote exact strings, state placement and typography; proofread output.",
                            "A poster of [subject] with the exact headline \"[your words]\" at the top."),
    "commercial": Family("Positioned for commercial use", "Described by its maker as designed with commercial use in mind. Read the licence yourself.", "work where licensing matters",
                         "Read the licence terms before commercial use.", "Verify licence terms for your use; positioning is not a licence."),
    "design_tools": Family("Design workflow", "Fit into design work such as vector or creative-suite tasks.", "design workflows",
                           "Say where the result will be used.", "State target format, dimensions and brand constraints."),
    "video_gen": Family("Video generation", "Create short videos from a description.", "creating video",
                        "Describe one scene: who or what, the action, the setting and the mood.", "One shot per prompt: subject, action, setting, camera, lighting, mood; stitch sequences externally.",
                        "[Subject] [action] in [setting], [camera movement], [lighting], [mood]."),
    "image_to_video": Family("Image to video", "Start a video from a picture you provide.", "animating a still image",
                             "Provide a clear picture and describe how it should move.", "Supply a clean start frame; describe motion only, not what is already visible."),
    "camera": Family("Camera and motion control", "Guide camera or motion in a video.", "directing shots",
                     "Name the camera movement you want, such as slow zoom or pan.", "Use explicit camera verbs and one movement per shot."),
    "video_audio": Family("Sound with video", "Generate audio along with video.", "video that needs sound", "Describe the sounds or dialogue you expect.", "Specify dialogue, ambience and effects separately."),
    "slides": Family("Presentations", "Help create slide decks.", "building presentations",
                     "Give the topic, audience, number of slides and your key points.", "Provide outline, audience, slide count and source material; verify every figure.",
                     "A [number]-slide presentation on [topic] for [audience]. Key points: [points]."),
    "doc_gen": Family("Document creation", "Help create documents.", "creating documents", "Describe the document's purpose and sections.", "Give an outline and source material; check facts."),
    "ui_design": Family("Interface design", "Help design app or website screens.", "wireframes and mock-ups",
                        "Describe the screen, its users and what they need to do.", "Specify user, task, screen states, constraints and design tokens.",
                        "Design a [screen] for [users] who need to [task]. Include [elements]."),
    "web_build": Family("Building websites or apps", "Help create websites or simple apps.", "prototyping websites and apps",
                        "Describe the pages you need and what each should do. Test the result before sharing it.", "Define pages, data, states and acceptance checks; review generated code and security before shipping."),
    "graphic": Family("Graphics and templates", "Help make posters, social posts and similar designs.", "marketing and social graphics",
                      "Say the size, audience and the exact words to include.", "Give dimensions, exact copy and brand constraints."),
    "collaboration": Family("Collaboration", "Let several people work together.", "team work", "Agree who edits what.", "Check sharing and access settings.", distinctive=False),
    "platform": Family("Developer platform or API", "Give developers programmatic access to models.", "building software that calls models",
                       "This is mainly for people who write code. Start from the provider's quick-start guide.",
                       "Read auth, limits, data-handling and pricing docs; pin model ids; handle errors and rate limits."),
    "embeddings": Family("Embeddings", "Turn content into numbers so software can compare meanings. It does not chat.", "search and retrieval systems",
                         "This is used from code, not by typing questions.", "Use one embedding model per index; chunk consistently; measure retrieval quality on your data."),
    "open_weights": Family("Open weights", "The model's weights are published, so it can be run on your own systems.", "self-hosting",
                           "Running it yourself needs suitable hardware and technical knowledge.", "Check licence, hardware requirements and the exact weight revision."),
    "enterprise": Family("Organisation deployment", "Offer options for organisations.", "organisational use", "Ask your organisation what is allowed.", "Confirm data handling, residency and contractual terms.", distinctive=False),
    "tools": Family("Tool calling", "Let software the model is connected to call functions you define.", "connecting a model to your own functions",
                    "This is set up in code. Describe each tool, its inputs and when to use it, and check every call before it changes or sends anything.", "Define narrow, typed tool schemas; validate arguments; require confirmation for side effects."),
    "structured": Family("Structured output", "Return data in a set structure.", "machine-readable output", "Show the exact structure you need.", "Supply a JSON schema and validate every response."),
}

# approved-product feature tags -> family
TAGS: Dict[str, str] = {
    **{t: "writing" for t in ("writing",)}, **{t: "reasoning" for t in ("reasoning", "analysis")}, "math": "math", "general-purpose": "general", "humor": "general",
    **{t: "coding" for t in ("coding", "refactor", "debugging", "code-transformation")}, "ide": "ide", "autocomplete": "ide", "agent": "agent", "autonomous-tasks": "agent",
    "codebase-aware": "multi_file", "multi-file-edit": "multi_file", "terminal": "terminal", "code-review": "code_review", "pull-requests": "code_review", "github": "code_review",
    "security-scanning": "security", "aws": "cloud", "cloud": "cloud", "research": "research", "fact-finding": "research", "citations": "citations",
    "web-search": "live_info", "current-events": "live_info", "summarization": "summarization",
    **{t: "documents" for t in ("long-context", "document-upload", "file-analysis", "documents")}, "multimodal": "multimodal",
    **{t: "tts" for t in ("text-to-speech", "narration")}, "voice-cloning": "voice_clone", "dubbing": "dubbing", "speech-to-text": "stt", "transcription": "stt",
    "voice-agents": "voice_agent", "conversational-voice": "voice_agent", "low-latency": "voice_agent", "multilingual": "languages", "indian-languages": "languages", "translation": "translation",
    **{t: "music" for t in ("music", "song", "vocals", "lyrics-to-song", "instrumental", "soundtrack")},
    **{t: "image_gen" for t in ("image-generation", "photorealism", "artistic", "stylised", "illustration", "concept-art", "aesthetic", "prompt-adherence", "instruction-following", "consistent-subjects", "text-prompt")},
    "image-editing": "image_edit", "multi-image-blend": "image_edit", "text-rendering": "text_in_image", "text-effects": "text_in_image", "commercially-safe": "commercial",
    "vector": "design_tools", "creative-cloud": "design_tools", "design-workflow": "design_tools",
    **{t: "video_gen" for t in ("text-to-video", "cinematic", "storyboard", "film-production", "social-video", "motion")}, "image-to-video": "image_to_video",
    "camera-control": "camera", "creative-controls": "camera", "motion-control": "camera", "native-audio": "video_audio",
    **{t: "slides" for t in ("slides", "presentation", "pitch-deck")}, "document-generation": "doc_gen", "google-workspace": "doc_gen",
    **{t: "ui_design" for t in ("ui-design", "wireframe", "mockup", "design-system", "prototype")}, **{t: "web_build" for t in ("web-app", "landing-page", "website", "web-pages", "no-code")},
    **{t: "graphic" for t in ("poster", "flyer", "templates", "brand-kit")}, "collaboration": "collaboration",
    **{t: "platform" for t in ("api-access", "inference-api", "unified-api", "model-hub", "multi-provider", "model-switching", "fallback-routing", "fast-inference", "datasets", "fine-tuning")},
    "embeddings": "embeddings", "open-weights": "open_weights", "self-host": "open_weights", "enterprise": "enterprise", "private-deployment": "enterprise",
}
# registry / catalogue capability keys -> family
CAPABILITY_KEYS: Dict[str, str] = {
    "general-assistant": "general", "text-generation": "text", "writing": "writing", "reasoning": "reasoning", "analysis": "reasoning", "math": "math", "coding": "coding",
    "image_understanding": "vision", "video-understanding": "video_in", "audio_input": "audio_in", "file_input": "documents", "long-context": "documents", "multimodal": "multimodal",
    "speech-to-text": "stt", "text-to-speech": "tts", "speech-translation": "speech_translation", "translation": "translation", "embedding": "embeddings", "retrieval": "embeddings",
    "tool_calling": "tools", "structured_output": "structured", "image-generation": "image_gen", "image-editing": "image_edit", "video-generation": "video_gen", "music-generation": "music",
}
# tags whose meaning depends on what kind of product carries them
CONTEXTUAL: Dict[str, Dict[str, str]] = {
    "voice": {"music_voice": "tts", "*": "voice_chat"}, "real-time": {"music_voice": "voice_agent", "*": "live_info"},
    "realism": {"video": "video_gen", "*": "image_gen"}, "social-media": {"document_design": "graphic", "*": "live_info"},
}


def family_for(tag: str, category: Optional[str] = None) -> Optional[str]:
    if tag in CONTEXTUAL:
        return CONTEXTUAL[tag].get(category or "", CONTEXTUAL[tag]["*"])
    return TAGS.get(tag) or CAPABILITY_KEYS.get(tag)
