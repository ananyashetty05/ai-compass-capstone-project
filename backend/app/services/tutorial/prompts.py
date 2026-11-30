"""Detailed prompt and usage templates.

Every template belongs to ONE capability family and is only used when the model's own record lists that family; a template never relies on a
capability outside its family (no "attach a file" unless the family is about files, no "search the web" unless it is about current information).
They are general good practice for that kind of work, not claims about how a particular model behaves. Text in [square brackets] is for the user to fill in.

Per family:  starter  - short first attempt          why_starter
             detailed - full, structured request     why_detailed
             refine   - follow-ups that improve a first result
             pro      - compact, high-control version for experienced users
"""
from __future__ import annotations

from typing import Dict, NamedTuple, Optional, Tuple


class Prompt(NamedTuple):
    starter: str
    detailed: str
    refine: Tuple[str, ...]
    pro: str
    why: str          # why the detailed version works


P: Dict[str, Prompt] = {
    "general": Prompt(
        "I need help with [task]. Ask me any questions you need before you start.",
        "Goal: [what you want to end up with]\nAbout me: [your role and what you already know]\nBackground: [facts it cannot guess]\nMust include: [points]\nMust avoid: [points]\nFormat: [for example a short list, a table or an email]\nIf anything is unclear, ask me before answering.",
        ("Make that shorter and keep only what I need to act on.", "Which parts are you least sure about, and why?", "Give me a different approach and say when each one is better."),
        "Goal: [outcome]. Context: [facts]. Constraints: [limits]. Output: [schema]. State assumptions; ask if a required fact is missing.",
        "It gives the goal, the missing background and the output shape, so less has to be guessed."),
    "writing": Prompt(
        "Write a [type of text] to [reader] about [topic] in a [tone] tone.",
        "Write a [type of text].\nReader: [who they are and what they already know]\nPurpose: [what they should think or do afterwards]\nKey points, in order: [points]\nTone: [for example warm, formal, direct]\nLength: [number] words at most\nKeep unchanged: [names, dates, figures]\nThen list anything you had to assume.",
        ("Cut this by a third without losing a key point.", "Rewrite the opening so the main request is in the first sentence.", "Show two other versions: one more formal, one friendlier."),
        "Draft [type] for [reader]; objective: [action]. Points: [list]. Tone: [tone]. ≤[n] words. Preserve verbatim: [facts]. Return draft, then assumptions.",
        "Naming the reader and the action wanted shapes tone and length better than asking for 'good' writing."),
    "text": Prompt(
        "Write [what] for [who].",
        "Task: [what to write]\nAudience: [who]\nExample of the style I want:\n[paste a short example]\nRules: [length, tone, words to avoid]\nOutput only the finished text.",
        ("Follow the example's style more closely.", "Keep the meaning but use simpler words."),
        "Task: [x]. Exemplar:\n[example]\nHard rules: [list]. Output the text only.",
        "One concrete example shows the style more precisely than adjectives."),
    "reasoning": Prompt(
        "Help me work through this problem step by step: [problem].",
        "Problem: [full statement]\nWhat I know: [facts and figures]\nWhat I need to decide: [question]\nConstraints: [limits]\nPlease: 1) list your assumptions, 2) compare at least two approaches, 3) give your answer, 4) show how I can check it myself.",
        ("Which assumption would change your answer if it were wrong?", "Check your answer a different way and report any disagreement.", "Argue the strongest case against your recommendation."),
        "Problem: [statement]; givens: [data]. Return: assumptions, ≥2 approaches with trade-offs, recommendation, independent verification step.",
        "Asking for assumptions and a check makes mistakes visible instead of hidden inside a confident answer."),
    "math": Prompt(
        "Solve this and show the main steps: [exact problem].",
        "Solve: [exact problem, with all symbols and units]\nLevel: explain it for someone who knows [topic]\nShow each key step, then verify the result by a second method or by substituting it back.",
        ("Explain the step I marked: [step].", "Give me a similar problem to try myself, without the answer."),
        "Solve [statement]. Derivation, final result with units, then an independent verification.",
        "A second method catches arithmetic and algebra slips."),
    "coding": Prompt(
        "Here is my code and the error. What is wrong?\n[paste code]\n[paste error]",
        "Language and version: [language and version]\nWhat the code should do: [goal]\nCode (smallest part that shows the problem):\n[paste code]\nExact error or wrong output:\n[paste it]\nExpected instead: [behaviour]\nConstraints: [libraries you may or may not use]\nPlease: explain the cause, show the corrected code, and add a test that fails before the fix and passes after. If you need more code, ask before guessing.",
        ("List the edge cases your fix does not handle.", "Make the smallest change that fixes it, as a diff.", "Explain this fix as if I am new to the language."),
        "[lang/version]. Repro:\n[code]\nObserved: [error]. Expected: [behaviour]. Constraints: [deps, perf]. Return: root cause, minimal diff, regression test. Do not change public interfaces.",
        "A small reproducing example plus the expected behaviour lets the cause be found instead of guessed."),
    "ide": Prompt(
        "// Write a function that [does what].",
        "// Function: [name]\n// Takes: [inputs and their types]\n// Returns: [output]\n// Must handle: [edge cases]\n// Follow the style of: [nearby function in this file]",
        ("Add tests for the edge cases listed above.", "Explain what this suggestion does before I accept it."),
        "// signature: [name(args) -> type]\n// invariants: [list]; errors: [behaviour]; match conventions in [file]",
        "In an editor, a precise comment and signature next to the code steer suggestions better than a separate description."),
    "agent": Prompt(
        "Please [task]. Show me your plan first.",
        "Task: [what needs doing]\nDone means: [a test or check that must pass]\nYou may change: [files or areas]\nDo not touch: [files or areas]\nFirst show a short plan and wait for my approval. After each step, say what changed and what you checked.",
        ("Stop and summarise what has changed so far.", "Undo the last change and try a smaller one."),
        "Objective: [x]. Acceptance: [command/check]. Scope: [allow-list]; forbidden: [paths/actions]. Plan → approval → small commits; report diffs and check results.",
        "A checkable definition of done and a clear boundary keep a multi-step task from drifting."),
    "multi_file": Prompt(
        "Explain how [feature] works across this project.",
        "Change wanted: [behaviour]\nStart looking at: [files or folders]\nMust keep working: [features or tests]\nFirst list every file you expect to change and why. Wait for my approval before editing.",
        ("Which callers could this break?", "Split this into two smaller changes."),
        "Change: [spec]. Entry points: [paths]. Invariants: [list]. Return impact analysis (files, callers, risks) before any edit.",
        "Seeing the affected files first catches a wrong assumption before anything is edited."),
    "terminal": Prompt(
        "Which command would [goal]? Explain it before running it.",
        "Goal: [what you want]\nSystem: [operating system and shell]\nFor each command: explain it, say what it will change, and wait for my approval. Never delete or overwrite files without asking.",
        ("Show a dry run that changes nothing.", "How do I undo that?"),
        "[os/shell]. Goal: [x]. Prefer dry-run; explain side effects; require confirmation for destructive operations.",
        "Reviewing each command first prevents accidental data loss."),
    "code_review": Prompt(
        "Review this change for bugs:\n[paste diff]",
        "This change is meant to: [intent]\nRisky areas: [e.g. input handling, concurrency]\nDiff:\n[paste diff]\nReport real bugs first, then risks, then style. For each: the line, what goes wrong, an input that triggers it, and a fix.",
        ("Which finding would you fix first, and why?", "What tests are missing?"),
        "Intent: [x]. Diff:\n[diff]\nRank by severity; each finding needs line, failing scenario, fix. Omit style unless it hides a bug.",
        "Asking for a triggering input separates real defects from guesses."),
    "security": Prompt(
        "Check this code for security problems:\n[paste code]",
        "What this code does: [purpose]\nWho can send it input: [users, other services]\nCode:\n[paste code, with all secrets removed]\nList possible weaknesses with how each could be abused, how confident you are, and a fix.",
        ("How could I confirm the first finding is real?",),
        "Threat model: [actors, trust boundaries]. Code (secrets removed):\n[code]\nFindings with exploit path, confidence, remediation.",
        "Saying who controls the input focuses the review on realistic risks. Treat findings as leads to verify."),
    "cloud": Prompt(
        "How do I [goal] using [cloud service]?",
        "Goal: [what you need]\nService and region: [names]\nRuntime: [language or version]\nPermissions allowed: [limits]\nCost limit: [amount]\nGive steps, the minimum permissions needed, and how to undo them. Do not ask for access keys.",
        ("Show the least-privilege version of those permissions.",),
        "[service, region, runtime]. Goal: [x]. Least privilege, cost bound [y], include rollback. No credentials in output.",
        "Limits on permissions and cost avoid broad or expensive setups."),
    "research": Prompt(
        "Help me research [topic]. Start by asking what I need to know.",
        "Research question: [one sentence]\nScope: [period, region, what to leave out]\nSources I trust: [types or names]\nStructure: summary, evidence for, evidence against, open questions\nMark each claim as well supported, disputed or uncertain. Do not invent sources: if you cannot check something, say so.",
        ("Which claim here rests on the weakest evidence?", "What would someone who disagrees say?", "List what I should verify myself before using this."),
        "RQ: [q]. Inclusion/exclusion: [criteria]. Output: claims with support level, counter-evidence, gaps. No unverifiable citations.",
        "A fixed question, scope and confidence labels make weak or invented claims much easier to spot."),
    "citations": Prompt(
        "Answer with sources: [question].",
        "Question: [question]\nFor every factual claim give the source and its date. Prefer original sources. Separate what a source says from your own interpretation.",
        ("Quote the exact passage that supports the first claim.", "Which sources are older than [date]?"),
        "[question]. Claim-level citations with dates; primary sources preferred; flag unsupported statements.",
        "Claim-by-claim sourcing lets you open each source and check it."),
    "live_info": Prompt(
        "What is the latest on [topic]? Include dates.",
        "Topic: [topic]\nPeriod: since [date]\nGive each development with its date and where it was reported. Say what is confirmed and what is only reported.",
        ("What has changed since the oldest item you listed?",),
        "[topic] since [date]: dated items, source per item, confirmed vs reported.",
        "Dates show whether 'latest' really is recent."),
    "summarization": Prompt(
        "Summarise this:\n[paste text]",
        "Summarise the text below.\nReader: [who]\nLength: [number] bullet points\nAlways keep: decisions, dates, figures, open questions\nUse only what is in the text. Mark anything unclear.\n[paste text]",
        ("What did you leave out that might matter?", "Give a one-sentence version."),
        "Summarise for [reader] in [n] bullets; preserve decisions/figures/open items; no outside facts; flag ambiguity.\n[text]",
        "Naming what must survive protects the details summaries usually drop."),
    "documents": Prompt(
        "[Attach the document] What are the main points?",
        "[Attach or paste the document]\nQuestion: [specific question]\nAnswer using only this document. Quote the passage that supports each point and give its section or page. If the document does not say, tell me.",
        ("Which sections disagree with each other?", "List every date and amount with where it appears."),
        "[document] Q: [q]. Answer from the document only; quote + location per claim; say 'not stated' where absent.",
        "Asking for quotes makes it easy to check the answer against the document."),
    "vision": Prompt(
        "[Attach image] What does this show?",
        "[Attach image]\nWhat I need to know: [question]\nFocus on: [part of the image]\nDescribe only what is visible. If text or numbers are hard to read, say which ones instead of guessing.",
        ("Read the text in the image exactly, line by line.", "How confident are you about that detail?"),
        "[image] Task: [q]; region: [area]. Visible evidence only; flag illegible values.",
        "A specific question and a no-guessing rule reduce invented details."),
    "video_in": Prompt(
        "[Attach video] What happens in this video?",
        "[Attach video, within the provider's limits]\nFocus: from [time] to [time]\nQuestion: [what you need]\nGive timestamps for each point and say if something is unclear.",
        ("List the key moments with timestamps.",),
        "[video] window [t1–t2]; [q]; timestamped answers; flag uncertainty.",
        "Timestamps let you jump to the moment and check it."),
    "audio_in": Prompt(
        "[Attach audio] What is said here?",
        "[Attach clear audio]\nSpoken language: [language]\nI need: [for example the decisions made]\nMark words you could not hear clearly.",
        ("List names and numbers you were unsure about.",),
        "[audio] lang=[x]; extract [y]; mark low-confidence spans.",
        "Flagging unclear words tells you what to replay."),
    "voice_chat": Prompt(
        "(Say) \"I want to practise [topic]. Ask me one question at a time.\"",
        "(Say) \"Help me with [goal]. Keep each answer under a few sentences. Repeat back any names and numbers I give you, and ask before assuming anything.\"",
        ("(Say) \"Repeat the last answer more slowly and simply.\"",),
        "(Say) \"Terse answers; read back all identifiers and figures; confirm before acting.\"",
        "Short turns and read-backs catch mis-heard words early."),
    "tts": Prompt(
        "Text to speak:\n[one or two sentences]",
        "Text to speak, exactly as written:\n[your final text in the normal script of the language]\nBefore generating: write numbers, dates and abbreviations as they should be said (for example 'twenty twenty-six'), and spell unusual names the way they sound. Use punctuation where you want pauses.",
        ("Regenerate only the sentence that sounded wrong, with the word re-spelt.", "Add a comma or line break where a pause is needed."),
        "Normalised script (numbers/dates/acronyms expanded; names respelt); punctuate for prosody; audition one representative paragraph before batch.",
        "Voices read what is written, so preparing the text fixes most pronunciation problems before they happen."),
    "stt": Prompt(
        "Recording: [file]\nSpoken language: [language]",
        "Job notes for this transcription:\nRecording: [clear audio file]\nSpoken language(s): [languages]\nNames and technical terms to expect: [list]\nSpeakers: [how many]\nAfter transcribing: check names, numbers and dates against the audio.",
        ("Re-run the unclear section as a separate short clip.",),
        "audio=[file]; language hint=[x]; terms=[list]; score WER/CER on a hand-checked sample before relying on it.",
        "Language and term hints, plus a spot-check, matter more than any wording."),
    "translation": Prompt(
        "Translate this from [language] to [language]:\n[text]",
        "Translate from [source language] to [target language].\nReader: [who]\nRegister: [formal or informal]\nKeep unchanged: [names, product terms]\nUse these terms: [source = target]\nAfter the translation, list phrases that were hard to translate and why.\n[text]",
        ("Translate your version back to the original language so I can compare meaning.", "Make it more formal without changing the meaning."),
        "[src]→[tgt], register [r]. Glossary: [pairs]. Do-not-translate: [list]. Return translation + ambiguities.\n[text]",
        "A glossary and register remove the choices a translator would otherwise guess. Have a fluent reader check anything important."),
    "speech_translation": Prompt(
        "[Provide audio] Translate this from [language] into [language].",
        "[Provide clear audio]\nSpoken language: [language]\nTranslate into: [language]\nOutput needed: [text, audio or both, if the product offers it]\nNames and terms to keep: [list]\nHave a bilingual person check anything important.",
        ("Show the transcript in the original language so it can be checked.",),
        "[audio] [src]→[tgt], output [type], term list [x]; bilingual QA on a sample.",
        "Naming both languages avoids wrong automatic detection."),
    "languages": Prompt(
        "Please answer in [language].",
        "Answer in [language], for readers in [region]. Use [formal or informal] language. If you are unsure a phrase is natural, say so.",
        ("Which phrases would a native speaker say differently?",),
        "Output [language/locale], register [r]; flag low-confidence phrasing.",
        "Confirm your exact language is supported for this task before relying on it."),
    "voice_clone": Prompt(
        "I have permission to use this voice. Text to speak: [text]",
        "Before you start: written permission from the speaker for [use] is on file.\nSample: [clean recording of that speaker]\nTest text: [two sentences]\nListen for accuracy and label the result as synthetic when you publish it.",
        ("Try the same test text again with a cleaner sample.",),
        "Consent record → clean reference → A/B on fixed test lines → disclose synthetic audio.",
        "Consent and disclosure protect the speaker and you."),
    "dubbing": Prompt(
        "Dub this into [language]: [file]",
        "Source: [file], spoken in [language]\nDub into: [language]\nKeep these names and terms: [list]\nCheck meaning, timing and which voice is on which speaker before publishing.",
        ("Shorten this line so it fits the original timing: [line].",),
        "[src→tgt] with term list and speaker map; QA timing, meaning, attribution.",
        "A term list and speaker map avoid the most common dubbing errors."),
    "voice_agent": Prompt(
        "Test line: \"[something a real user would say]\"",
        "Agent's job: [task]\nTest with: accents [list], background noise, interruptions and one off-topic request\nIt must hand over to a person when: [cases]\nRecord what it heard, what it said and how long it took.",
        ("Replay the failed turn and change one setting.",),
        "Scripted eval: ASR accuracy, turn latency, barge-in, fallback/escalation paths on your own audio.",
        "Testing with realistic speech shows problems a typed test cannot."),
    "music": Prompt(
        "A [genre] song about [topic].",
        "Genre: [genre]\nMood: [mood]\nTempo: [slow, medium, fast]\nInstruments: [list]\nVocals: [voice style, or instrumental]\nStructure: [for example intro, verse, chorus]\nLyrics theme: [topic]\nUse: [where it will play] (check the licence for this use)",
        ("Keep the melody idea but make the chorus more energetic.", "Same style, instrumental only."),
        "[genre], [bpm/feel], [instrumentation], [vocal/instrumental], structure [A-B-A], mood arc [x→y]; verify usage rights.",
        "Describing structure and instruments gives far more control than naming a genre alone."),
    "image_gen": Prompt(
        "A [subject] in [setting].",
        "Subject: [who or what, with two or three details]\nSetting: [where and when]\nStyle: [e.g. photograph, watercolour, flat illustration]\nLighting: [e.g. soft morning light]\nFraming: [e.g. close-up, wide shot, eye level]\nColours and mood: [words]\nLeave out: [things you do not want]",
        ("Keep everything the same but change the lighting to [x].", "Move the subject to the left and leave empty space on the right."),
        "[subject+attributes], [environment], [medium/style], [lighting], [lens/framing], [palette]; exclude [x]. Change one variable per iteration.",
        "Naming each visual choice stops the generator from choosing it for you."),
    "image_edit": Prompt(
        "[Provide image] Change [one thing].",
        "[Provide image]\nChange: [exactly what]\nKeep unchanged: [faces, layout, text, colours]\nMake the edit match the existing lighting and style.",
        ("Undo that and make a subtler version.", "Apply the same change to the background only."),
        "[image] edit: [delta]; invariants: [list]; match light/perspective. One edit per pass.",
        "Saying what must not change protects the parts you like."),
    "text_in_image": Prompt(
        "A sign that says \"[words]\".",
        "A [poster or label] for [purpose].\nHeadline, spelled exactly: \"[words]\"\nSmaller line: \"[words]\"\nPlacement: headline at the top, smaller line below\nLettering: [bold, simple, high contrast]\nBackground: [description, kept plain behind the text]",
        ("Fix the spelling: the headline must read exactly \"[words]\".",),
        "[asset]; strings verbatim \"[H1]\", \"[sub]\"; placement/hierarchy [x]; high contrast; proofread output.",
        "Quoted exact strings and a plain area behind them improve readable lettering."),
    "video_gen": Prompt(
        "[Subject] [doing something] in [place].",
        "One shot only.\nSubject: [who or what]\nAction: [one clear movement]\nSetting: [place and time]\nCamera: [e.g. slow push-in, static]\nLighting and mood: [words]\nStyle: [e.g. realistic, animated]",
        ("Same shot, but slow the action down.", "Keep the scene and change only the camera movement."),
        "One shot: [subject], [action beat], [environment], [camera move], [light], [grade]. Build sequences in an editor.",
        "One subject and one action per shot is easier to control than a whole story."),
    "image_to_video": Prompt(
        "[Provide picture] Make [element] move.",
        "[Provide a clear starting picture]\nWhat moves: [element and how]\nWhat stays still: [elements]\nCamera: [movement or none]\nDo not add new objects.",
        ("Less movement; keep the face unchanged.",),
        "[start frame]; motion only: [vectors]; static: [list]; camera: [move]. Don't re-describe the frame.",
        "The picture already shows the scene, so describe only the motion."),
    "camera": Prompt(
        "Slow zoom in on [subject].",
        "Camera move: [pan, tilt, dolly or zoom], [direction], [speed]\nStarts on: [framing]\nEnds on: [framing]\nSubject movement: [or none]",
        ("Same move, half the speed.",),
        "[move] [direction] [speed]; start→end framing; one move per shot.",
        "Start and end framing make the movement unambiguous."),
    "video_audio": Prompt(
        "[Scene], with the sound of [sound].",
        "Scene: [what we see]\nDialogue: [exact line, and who says it]\nAmbience: [background sound]\nEffects: [specific sounds and when]",
        ("Remove the music and keep the ambience.",),
        "Visual [x]; dialogue verbatim [y]; ambience [z]; timed SFX.",
        "Listing speech, background and effects separately avoids a muddled mix."),
    "slides": Prompt(
        "Make a presentation about [topic].",
        "Topic: [topic]\nAudience: [who] and what they should do afterwards: [action]\nSlides: [number]\nOne main message per slide, in the slide title\nMy key points and source material: [paste]\nStyle: [brand or tone]\nDo not invent figures; mark where a number is needed.",
        ("Turn slide [n] into a simple visual.", "Cut it to [number] slides without losing the main argument."),
        "[n] slides for [audience]→[decision]. Assertion titles, one idea each; source only from:\n[material]; placeholders for missing data.",
        "A message in each title keeps the deck focused, and banning invented figures keeps it honest."),
    "doc_gen": Prompt(
        "Draft a document about [topic].",
        "Document: [type]\nReader and purpose: [who, why]\nHeadings: [outline]\nSource material: [paste]\nLength: [limit]\nUse only the material; mark gaps as [to confirm].",
        ("Tighten section [name].",),
        "[doc type], outline [x], source-bound, gaps marked, ≤[n] words.",
        "An outline plus source material keeps the draft accurate."),
    "ui_design": Prompt(
        "Design a [screen] for [purpose].",
        "Screen: [name]\nUser and their goal: [who, what]\nMust show: [content and actions, in priority order]\nStates: empty, loading, error, success\nDevice: [phone, desktop]\nStyle: [brand colours, tone]\nMake text readable and buttons easy to tap.",
        ("Show the error state for this screen.", "Simplify: what can be removed?"),
        "[screen]; user job [x]; priority content [list]; states [empty/loading/error/success]; breakpoints; tokens; accessibility checks.",
        "Listing states and priorities produces a usable screen rather than only a pretty one."),
    "web_build": Prompt(
        "Build a simple page for [purpose].",
        "What I am building: [site or app]\nUsers: [who]\nPages: [list, with what each does]\nData it stores: [fields, or none]\nIt works when: [checks you can do yourself]\nKeep it simple. Explain how to preview it, and do not publish it without asking me.",
        ("It fails when I [action]. Expected: [result].",),
        "Spec: pages, data model, states, acceptance checks. Review generated auth/data handling and dependencies before shipping.",
        "Checks you can run yourself show whether it actually works."),
    "graphic": Prompt(
        "A [poster or post] about [topic].",
        "Format and size: [e.g. square social post]\nAudience: [who]\nExact words: \"[headline]\" / \"[details]\"\nVisual: [main image idea]\nBrand: [colours, fonts]\nPriority: headline first, then date or action.",
        ("Make the headline larger and remove one element.",),
        "[format/size]; copy verbatim; hierarchy 1) [x] 2) [y]; brand tokens; safe margins.",
        "Exact copy and a priority order make the design readable at a glance."),
    "design_tools": Prompt(
        "I need [asset] for [use].",
        "Asset: [what]\nWhere it will be used: [print, web, packaging]\nSize and format: [details]\nBrand rules: [colours, spacing]\nIt must stay editable.",
        ("Give a single-colour version.",),
        "[asset], target [medium], dimensions/format, brand constraints, editability.",
        "Stating the destination avoids rework on size and format."),
    "tools": Prompt(
        "You can use the tool [tool name] to [what it does]. Use it when needed.",
        "Tool: [name]\nWhat it does: [one sentence]\nInputs: [name, type, required or not]\nUse it when: [cases]\nDo not use it when: [cases]\nAsk for confirmation before anything that changes or sends data.",
        ("Show which tool inputs you intend to send before calling it.",),
        "Narrow typed tool schemas; validate arguments server-side; allow-list side effects; require confirmation; log calls.",
        "Clear inputs and limits stop a tool being called wrongly. Your software must still check every call."),
    "structured": Prompt(
        "Reply as a table with columns [a], [b], [c].",
        "Return only data in this structure:\n{\"[field]\": \"[type and meaning]\", \"[field]\": \"[type and meaning]\"}\nUse null when a value is unknown. Do not add extra fields or commentary.\nInput:\n[paste]",
        ("The output did not match the structure: [problem]. Return it again.",),
        "Schema:\n[json schema]\nOutput JSON only; null for unknown; validate and retry on failure.",
        "A fixed structure with an explicit 'unknown' value is easy to check automatically."),
    "embeddings": Prompt(
        "Test items: [five short texts and one search phrase]",
        "Evaluation plan:\nContent to index: [what]\nHow it is split: [size and overlap]\nTest set: [real questions with the right answer marked]\nMeasure: how often the right item is in the top results\nChange one thing at a time.",
        ("Compare two chunk sizes on the same test set.",),
        "Fix model id; chunk [size/overlap]; labelled query set; recall@k / MRR; re-embed on model change.",
        "Without a test set you cannot tell whether search got better."),
    "platform": Prompt(
        "First test: send one short, harmless request and check the response.",
        "Integration checklist:\n1. Read authentication, limits, pricing and data-handling pages\n2. Choose one model and record its exact ID\n3. Keep the key in a secret store, never in code\n4. Handle errors, time-outs and rate limits\n5. Set a spending limit if offered\n6. Test with a small set of real examples",
        ("Add logging that never records keys or personal data.",),
        "Pin model ids; backoff on 429/5xx; budgets and alerts; redact logs; eval set before switching models.",
        "Doing the safety steps first avoids leaked keys and surprise costs."),
    "open_weights": Prompt(
        "Before downloading: read the licence and the hardware needs.",
        "Check before running it yourself:\n1. Licence allows your use\n2. Memory and hardware needed\n3. Exact model files and version\n4. Where your data goes when you run it\n5. Test it on harmless examples first",
        ("Record the exact version you tested.",),
        "Verify licence, resource envelope, revision hash, runtime; benchmark on your own eval set.",
        "Self-hosting makes you responsible for the licence, hardware and safety checks."),
}
# families without their own template reuse the closest one only when it needs no extra capability
ALIAS = {"commercial": None, "collaboration": None, "enterprise": None}


def get(family: str) -> Optional[Prompt]:
    return P.get(family)


# Vague-versus-better pairs, by how the model is used (and a coding variant for chat tools that list coding).
COMPARE = {
    "coding": ("Fix my code.", "This function should return the total price. For an empty list it raises [exact error]. Here is the function: [code]. Explain the cause and show the fix.",
               "It states the goal, the exact failure and includes the code."),
    "chat": ("Help me with my email.", "Write a short, polite email to [person] asking to move our meeting from [day] to [day]. Under 80 words.",
             "It says who it is for, what you want, the tone and the length."),
    "creative_image": ("A nice dog picture.", "A golden retriever puppy sitting in autumn leaves, soft morning light, close-up at eye level, realistic photograph.",
                       "It names the subject, setting, light, framing and style."),
    "creative_video": ("A cool beach video.", "One shot: waves rolling onto an empty beach at sunset, camera slowly moving forward at knee height, warm calm mood.",
                       "It describes one scene, one movement and the mood."),
    "creative_music": ("Make a happy song.", "An upbeat acoustic pop song about a weekend trip, medium-fast tempo, guitar and hand claps, bright female vocals, with a repeating chorus.",
                       "It gives genre, tempo, instruments, voice and structure."),
    "speech_out": ("Mtg @ 3pm 5/6, ref #A12.", "The meeting is at three p.m. on the fifth of June. The reference is A, twelve.",
                   "Abbreviations, symbols and dates are written the way they should be spoken."),
    "speech_in": ("A noisy recording with no details.", "A close-microphone recording in a quiet room, with the spoken language and the unusual names listed beside it.",
                  "Clear audio and a few hints improve the transcript more than anything typed afterwards."),
    "translate": ("Translate this.", "Translate from English into [language] for a customer. Polite and formal. Keep the product name unchanged.",
                  "It states both languages, the reader, the tone and what must not change."),
}
