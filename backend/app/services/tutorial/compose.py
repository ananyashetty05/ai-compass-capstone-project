"""Builds the tutorial. Depth is a property of the STRUCTURE: each familiarity level has its own sections, not a trimmed copy of one text.

Section kinds: text | bullets | steps | examples | compare | tags | note.  ``basis``: "model" (from this model's record), "general" (guidance true of any such task),
"mixed". Each item may carry its own ``source`` label. Everything is plain text.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.services.tutorial import knowledge as K
from app.services.tutorial import prompts as PR
from app.services.tutorial import task_prompts
from app.services.tutorial.facts import BASIS_TEXT, DOCUMENTED, ModelFacts
from app.services.tutorial.task import TaskContext, language_name

NOT_ASSUMED = {"vision": "image input", "documents": "file or long-document input", "live_info": "web browsing", "tools": "tool calling"}
CONVERSATIONAL_KINDS = {"general", "writing", "text", "reasoning", "coding", "research"}


def section(sid: str, title: str, kind: str, *, body: Optional[str] = None, items: Optional[list] = None, examples: Optional[list] = None, basis: str = "model", tone: Optional[str] = None,
            pairs: Optional[list] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"id": sid, "title": title, "kind": kind, "basis": basis}
    if body:
        out["body"] = body
    if items:
        out["items"] = [i if isinstance(i, dict) else {"text": i} for i in items]
    if examples:
        out["examples"] = examples
    if pairs:
        out["pairs"] = pairs
    if tone:
        out["tone"] = tone
    return out


# ── facts about this model, shared by every level ────────────────────────────
def kind_label(f: ModelFacts) -> str:
    if f.record == "approved_product":
        return {"assistant": "AI assistant app", "image_model": "image generation product", "video_model": "video generation product", "audio_model": "audio, music or voice product",
                "design_tool": "design tool", "app_builder": "app and website builder", "coding_assistant": "coding assistant", "inference_platform": "inference platform for developers",
                "model_hub": "model hub for developers"}.get(f.product_kind or "", "AI product")
    fams = f.families()
    for fam, label in (("embeddings", "embedding model"), ("tts", "text-to-speech model"), ("stt", "speech-to-text model"), ("speech_translation", "speech translation model"),
                       ("translation", "translation model"), ("image_gen", "image generation model"), ("video_gen", "video generation model"), ("music", "music model")):
        if fam in fams and not ({"general", "text", "reasoning", "coding"} & set(fams)):
            return label
    return {"app": "AI application", "platform": "AI platform", "weights": "open-weight AI model"}.get(f.access, "AI model")


def interaction(f: ModelFacts) -> str:
    """How this entry is used: chat | creative | speech_out | speech_in | developer."""
    fams = set(f.families())
    if "embeddings" in fams and not fams & CONVERSATIONAL_KINDS:
        return "developer"
    if f.access == "platform":
        return "developer"
    if fams & {"image_gen", "video_gen", "music"} and not fams & CONVERSATIONAL_KINDS:
        return "creative"
    if "tts" in fams and not fams & CONVERSATIONAL_KINDS:
        return "speech_out"
    if fams & {"stt", "speech_translation"} and not fams & CONVERSATIONAL_KINDS:
        return "speech_in"
    if "translation" in fams and not fams & CONVERSATIONAL_KINDS:
        return "translate"
    if not fams:                                     # nothing recorded: never assume it chats or follows instructions
        return "creative" if f.output_type in ("image", "video") else "unknown"
    return "chat"


LANGUAGES_SHOWN = 14


def _language_rows(cap, first: tuple = ()) -> List[Dict[str, str]]:
    """Language support as labelled rows. Identical input and output lists are shown once."""
    def listed(tags) -> str:
        ordered = sorted(tags, key=lambda t: (t.split("-")[0] not in first, language_name(t)))          # what this request needs is never hidden
        names = [language_name(t) for t in ordered[:LANGUAGES_SHOWN]]
        return ", ".join(names) + (f" and {len(tags) - LANGUAGES_SHOWN} more (see the source)" if len(tags) > LANGUAGES_SHOWN else "")
    rows: List[Dict[str, str]] = []
    if cap.input_languages and set(cap.input_languages) == set(cap.output_languages):
        rows.append({"label": "Languages, in and out", "value": listed(cap.input_languages)})
    else:
        rows += [{"label": label, "value": listed(tags)} for label, tags in (("Input languages", cap.input_languages), ("Output languages", cap.output_languages)) if tags]
    if cap.pivot_language:
        rows.append({"label": "Language pairs", "value": f"Translation is documented only to or from {language_name(cap.pivot_language)}."})
    return rows


def _task_languages(task: Optional[TaskContext]) -> tuple:
    return tuple([*task.input_languages, *task.output_languages]) if task else ()


def capability_items(f: ModelFacts, text, first: tuple = (), ordered: Optional[list] = None) -> List[Dict[str, Any]]:
    items = []
    for c in (ordered if ordered is not None else ordered_capabilities(f)):
        fam = K.F[c.family]
        item = {"text": text(fam), "source": BASIS_TEXT[c.basis]}
        rows = _language_rows(c, first)
        if rows:
            item["details"] = rows
        if c.evidence_url:
            item["url"] = c.evidence_url
        items.append(item)
    for tag in f.unrecognised_tags[:6]:
        items.append({"text": f"Also listed: {tag}", "source": BASIS_TEXT["vendor_positioning" if f.record == "approved_product" else "catalogue_listed"]})
    return items


def distinguishing(f: ModelFacts) -> List[str]:
    return [K.F[c.family].label.lower() for c in ordered_capabilities(f) if K.F[c.family].distinctive and c.family not in GENERIC_FAMILIES | BACKGROUND_FAMILIES]


def what_it_is(f: ModelFacts) -> str:
    kind = kind_label(f)
    article = "an" if kind[0].lower() in "aeio" else "a"
    maker = f.developer or f.provider
    how = {"api": f" You reach it through {f.provider}'s API.",
           "weights": f" It is listed on {f.provider} with open weights; AI Compass has no record of a hosted API for it.",
           "unknown": " AI Compass has no record of how it is accessed."}.get(f.access, "")
    offered = f" It is offered through {f.provider}." if not how and f.developer and f.developer != f.provider else ""
    return f"{f.name} is {article} {kind} from {maker}.{how}{offered}"


def limitations(f: ModelFacts, plain: bool) -> List[str]:
    out: List[str] = []
    if f.retired:
        out.append(f"This entry is RETIRED{f' ({f.retires_at})' if f.retires_at else ''}. Do not start new work with it." + (f" {f.lifecycle_note}" if f.lifecycle_note else ""))
    elif f.deprecated:
        out.append(f"The provider has deprecated it{f'; it is due to shut down on {f.retires_at}' if f.retires_at else ''}. Plan to move to a replacement.")
    elif f.retires_at:
        out.append(f"A retirement date is recorded: {f.retires_at}.")
    for c in f.capabilities:
        if c.pivot_language:
            out.append(f"Translation is documented only to or from {language_name(c.pivot_language)}; other language pairs are not documented.")
    if f.access == "api":
        out.append("It is used through the provider's API. Without writing code or using an app that includes this model, you cannot use it directly." if plain
                   else "API access only in AI Compass's record: provider account and key required; provider limits and billing apply.")
    if f.access == "weights":
        out.append("No hosted API is recorded. Using it means running the weights yourself, which needs suitable hardware and technical setup, or finding a host that offers this exact model." if plain
                   else "No hosted API recorded: self-host (check hardware, runtime and licence) or confirm a third-party host serves this exact model.")
    if f.access == "unknown":
        out.append("AI Compass has no record of how this model is accessed. Confirm that with the provider first.")
    if not f.families():
        out.append("No capabilities are recorded, so AI Compass cannot say what this model does well or how it expects to be prompted.")
    if f.context_window:
        out.append(f"Listed maximum input is about {f.context_window:,} tokens" + (" (a token is a small piece of a word)." if plain else "."))
    listed_inputs = {"vision": "image", "documents": "file"}          # never deny an input the record itself lists as accepted
    absent = [label for fam, label in NOT_ASSUMED.items() if fam not in f.families() and listed_inputs.get(fam) not in f.input_types
              and not (fam in listed_inputs and f.has("multimodal"))]
    relevant = absent if interaction(f) in ("chat", "unknown") else []
    if relevant:
        out.append(f"AI Compass has no record that it supports {_either(relevant)}. Check the provider's page before relying on any of these.")
    if f.record == "approved_product":
        out.append("Its features here come from the vendor's own positioning. AI Compass has not tested them, and has no measured quality, speed or reliability for it.")
    elif f.record in ("catalogue", "application"):
        out.append("Its capabilities here are catalogue listings that AI Compass has not verified against the provider's documentation.")
    if f.pricing:
        out.append(f"Pricing: {f.pricing}. Check the current price and limits with the provider.")
    else:
        out.append("AI Compass has no verified pricing for it. Check with the provider.")
    return out


def access_steps(f: ModelFacts, plain: bool) -> List[str]:
    if f.retired:
        return ["This entry is retired, so there are no steps to start using it. Return to your results and choose another option, or check the provider's site for its replacement."]
    link = "Use the official link in this tutorial" if f.url else f"AI Compass has no verified link, so find {f.name} on {f.provider}'s official website"
    note = "AI Compass recommends models; it does not run this one for you."
    if f.access == "app":
        steps = [note, f"{link} to go to {f.name}.",
                 "Follow the sign-up, sign-in or installation steps the provider shows." + (" An account is listed as required." if f.requires_account else ""),
                 "Start a new session, chat or project, whichever the product offers.", "Enter your request. You can copy the optimised prompt from your AI Compass result.",
                 "Read the result, then ask for changes until it does what you need."]
    elif f.access == "platform":
        steps = [note, f"{link}. {f.name} is a developer platform: you use it to reach models from your own software" + (" (check whether it also offers a web page for trying models)." if plain else "."),
                 "Create an account and read the provider's quick-start guide.", "Follow that guide to choose a model and, if you are building software, create an access key.",
                 "Keep any key secret: never paste it into prompts, code you share or public places.", "Send a small test request before building further."]
    elif f.access == "weights":
        steps = [note, f"{link} to open the model's page.",
                 "Read the model card: what the model is for, what input it expects and its licence." + (" A model card is the publisher's description of a model." if plain else ""),
                 "Decide how to run it: on your own hardware, or through a hosting service that offers this exact model. AI Compass has no record of such a service.",
                 ("Running a model yourself needs technical setup. If that is not for you, go back to your results and look for a ready-to-use app." if plain
                  else "Pin the revision and runtime; size memory and hardware before downloading."),
                 "Test with a few harmless examples where you already know the right answer."]
    elif f.access == "unknown":
        steps = [note, f"{link} to see how {f.provider} offers this model.", "Confirm whether it is used in an app, through an API or by running it yourself.",
                 "Check its cost, licence and how it handles your data.", "Try a small, low-risk test first."]
    else:
        steps = [note, f"{link} to read how {f.provider} offers this model." + (" An API is a way for software to send requests to the model; using it normally needs some programming." if plain else ""),
                 f"Create a developer account with {f.provider} and get an API key.", f"Follow the official instructions and use the model ID '{f.endpoint_id or f.model_id}'. Confirm the ID in the provider's documentation.",
                 "Keep the key secret and set a spending limit if the provider offers one.", "Send a small test request and check the result before relying on it."]
    return steps


def compact_access(f: ModelFacts) -> str:
    if f.retired:
        return "Retired: choose a replacement."
    if f.access == "api":
        return f"API: model id '{f.endpoint_id or f.model_id}' via {f.provider}. AI Compass does not run it."
    if f.access == "weights":
        return f"Open weights on {f.provider} ('{f.model_id}'); no hosted API recorded. AI Compass does not run it."
    if f.access == "unknown":
        return "Access route not recorded; confirm with the provider. AI Compass does not run it."
    return f"Use it through the {f.provider} {'platform' if f.access == 'platform' else 'product'} (official link). AI Compass does not run it."


def prompt_guidance(f: ModelFacts) -> Dict[str, Any]:
    mode = interaction(f)
    if mode == "unknown":
        return section("prompt", "How to try it", "steps", basis="general", items=["Read the model page to find what input it expects. Do not assume it chats or follows instructions.", "Try one small input where you know what a good output looks like.", "Compare the output with what the model page describes.", "Only then use it on your own material."])
    if mode == "creative":
        return section("prompt", "How to describe what you want", "steps", basis="general", items=["Say what the main subject is.", "Add the setting, mood or style.", "Add any technical wish, such as framing, length or instruments, if the product offers it.", "Generate, look or listen, then change one thing at a time."])
    if mode == "translate":
        return section("prompt", "How to give it your text", "steps", basis="general", items=["Provide the text to translate, complete and in its original script.", "Set the language it is written in and the language you want.", "Say whether you need formal or informal language, if the product offers that.", "Try a short passage first and have it checked."])
    if mode == "speech_out":
        return section("prompt", "How to give it your text", "steps", basis="general", items=["Write the exact words you want spoken; it reads what you give it.", "Use the normal script of the language.", "Write unusual numbers, dates and names the way they should sound.", "Test one or two sentences before converting everything."])
    if mode == "speech_in":
        return section("prompt", "How to give it your audio", "steps", basis="general", items=["Use the clearest recording you have.", "Reduce background noise and people talking over each other where you can.", "State the spoken language if the product lets you.", "Check the provider's accepted file types and length limits."])
    if mode == "developer":
        return section("prompt", "How to send it work", "steps", basis="general", items=["Read the provider's quick-start for the request format.", "Start with one small, known input.", "Check the response before adding more.", "Handle errors and limits in your code."])
    return section("prompt", "How to write your request", "steps", basis="general", items=["Task: say what you want done, in one clear sentence.", "Context: give the background it cannot know.", "Constraints: length, tone, format and anything to avoid.", "Output: describe what a good result looks like."])


# Families that describe how or where something runs rather than what you ask it to do: listed after the working capabilities.
BACKGROUND_FAMILIES = {"open_weights", "enterprise", "commercial", "collaboration", "languages", "platform"}
GENERIC_FAMILIES = {"general", "text"}


def ordered_capabilities(f: ModelFacts, task: Optional[TaskContext] = None) -> list:
    """Most useful first: what the current request needs, then what sets the model apart, then general ability, then background properties. Stable."""
    def rank(c) -> int:
        if c.family in BACKGROUND_FAMILIES and not (f.access == "platform" and c.family == "platform"):
            return 4
        if c.family in GENERIC_FAMILIES:
            return 3
        if task and c.family in task.needs:
            return 0
        return 1 if K.F[c.family].distinctive else 2
    return sorted(f.capabilities, key=rank)


def featured(f: ModelFacts, task: Optional[TaskContext], limit: int) -> List[tuple]:
    """(family key, family, prompt set) for the first ``limit`` capabilities that have a template."""
    out = []
    for c in ordered_capabilities(f, task):
        p = PR.get(c.family)
        if p:
            out.append((c.family, K.F[c.family], p))
        if len(out) >= limit:
            break
    return out


def _example(title: str, variant: str, prompt: str, note: Optional[str] = None) -> Dict[str, str]:
    out = {"title": title, "variant": variant, "prompt": prompt}
    if note:
        out["note"] = note
    return out


def compare_section(f: ModelFacts, task: Optional[TaskContext]) -> Optional[Dict[str, Any]]:
    mode = interaction(f)
    if mode == "chat":
        key = "coding" if f.has("coding") and (task is None or task.kind == "coding" or [c.family for c in ordered_capabilities(f)][:1] == ["coding"]) else "chat"
        if key == "chat" and not f.has("general", "writing", "text"):
            return None
    elif mode == "creative":
        fams = set(f.families())
        key = "creative_music" if "music" in fams else "creative_video" if fams & {"video_gen", "image_to_video"} or f.output_type == "video" else "creative_image"
    elif mode in ("speech_out", "speech_in", "translate"):
        key = mode
    else:
        return None
    weak, better, why = PR.COMPARE[key]
    title = "A weak input and a better one" if mode in ("speech_out", "speech_in") else "A vague request and a better one"
    return section("compare", title, "compare", basis="general", pairs=[{"weak": weak, "better": better, "why": why}])


def task_prompt_section(f: ModelFacts, task: Optional[TaskContext], level: str) -> Optional[Dict[str, Any]]:
    """A template for the current request - only when the record shows the model can take that kind of request."""
    if task is None or f.retired or not f.capabilities:
        return None
    warning, ruled_out = task_check(f, task)
    if ruled_out:
        return None
    detailed, compact, why = task_prompts.for_task(task.kind)
    if not detailed:
        return None
    text = task.fill(compact if level == "proficient" else detailed)
    title = {"beginner": "A ready-to-adapt prompt for your current request", "intermediate": "Prompt for your current task", "proficient": "Template for this task"}[level]
    notes = (["Confirm the language support noted above first."] if warning else []) + (["Copy it, then replace everything in [square brackets]."] if level == "beginner" else [])
    return section("task_prompt", title, "examples", basis="general", body=" ".join(notes) or None,
                   examples=[_example(task.label.capitalize(), "Template", text, None if level == "proficient" else why)])


def covered_by_task_prompt(f: ModelFacts, task: Optional[TaskContext]) -> Optional[str]:
    """The family whose detailed template is already shown as the current-request prompt, so it is not printed twice."""
    return task_prompts.FAMILY_FOR_TASK.get(task.kind) if task and task_prompt_section(f, task, "beginner") else None


def _either(labels: List[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]


def refinements(f: ModelFacts, task: Optional[TaskContext], limit: int) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    covered = covered_by_task_prompt(f, task)
    if covered:                                  # with a current request, follow-ups stay about that request
        label = task.label[:1].upper() + task.label[1:]
        return [{"text": line, "source": label} for line in PR.P[covered].refine][:limit]
    for _, fam, p in featured(f, task, 3):
        out += [{"text": line, "source": fam.label} for line in p.refine[:2]]
    return out[:limit]


def task_check(f: ModelFacts, task: TaskContext) -> tuple:
    """(warning or None, whether the record RULES OUT offering a ready-made prompt). An unverified language list warns but does not rule it out;
    a missing capability, an undocumented language pair or a documented list that lacks the language does."""
    if task.needs and not f.has(*task.needs):
        return f"AI Compass has no record that {f.name} supports {task.label}. Check the provider's page before using it for this.", True
    for c in f.capabilities:
        pair = {*task.input_languages, *task.output_languages}
        if c.family in task.needs and c.pivot_language and task.input_languages and task.output_languages and c.pivot_language not in pair:
            return (f"Translating {', '.join(map(language_name, task.input_languages))} to {', '.join(map(language_name, task.output_languages))} is not documented: "
                    f"this model is documented only to or from {language_name(c.pivot_language)}."), True
    for direction, wanted in (("input", task.input_languages), ("output", task.output_languages)):
        if not wanted:
            continue
        # a language counts only where it is documented for THIS task's capability and direction
        have = {h.split("-")[0] for c in f.capabilities if c.family in task.needs and c.basis == DOCUMENTED for h in getattr(c, f"{direction}_languages")}
        missing = [language_name(t) for t in wanted if t not in have]
        if missing:
            if have:
                return f"{', '.join(missing)} is not in the documented {direction} languages AI Compass has for this model. Check before using it for this.", True
            return f"AI Compass has no verified language list for this, so it cannot confirm {', '.join(missing)} {direction}. Check the provider's supported languages first.", False
    return None, False


def task_support(f: ModelFacts, task: TaskContext) -> Optional[str]:
    return task_check(f, task)[0]


def task_sections(f: ModelFacts, task: Optional[TaskContext], level: str) -> List[Dict[str, Any]]:
    if task is None or f.retired:
        return []
    out = []
    warning = task_support(f, task)
    if warning:
        out.append(section("task_warning", "Check before using it for this task", "note", body=warning, tone="warning"))
    items = task.brief if level == "proficient" else task.checklist if level == "beginner" else task.checklist[:4]
    if level == "proficient":
        items = items[:2]
    title = {"beginner": "For your current request: what to include", "intermediate": "For your current task", "proficient": "This task"}[level]
    body = f"Your request looks like {task.label}. Give {f.name} the following:" if level == "beginner" else None
    out.append(section("current_task", title, "bullets", body=body, items=list(items), basis="general"))
    ready = task_prompt_section(f, task, level)
    if ready:
        out.append(ready)
    if task.sensitive:
        out.append(section("task_privacy", "Your request may contain sensitive information", "note", tone="warning", basis="general",
                           body="Remove passwords, keys and personal details before pasting it into any provider's product, and check how that provider handles data."))
    return out


def _cap_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def _description(f: ModelFacts) -> Optional[list]:
    """A stored description is always shown with who wrote it."""
    return [{"text": f.description, "source": f.description_basis}] if f.description else None


# ── the three tutorials ──────────────────────────────────────────────────────
def beginner(f: ModelFacts, task: Optional[TaskContext]) -> List[Dict[str, Any]]:
    mode = interaction(f)
    out = [section("what", "What is this?", "text", body=what_it_is(f), items=_description(f))]
    if f.capabilities or f.unrecognised_tags:
        out.append(section("can_help", "What did it help with?" if f.retired else "What can it help you with?", "bullets", items=capability_items(f, lambda c: c.plain, _task_languages(task), ordered_capabilities(f, task))))
        if not f.retired:
            out.append(section("when", "When should you use it?", "tags", body="Worth considering for the following. If your task needs something not listed here, choose something else.",
                               items=[_cap_first(K.F[c.family].good_for) for c in ordered_capabilities(f, task)][:6]))
    else:
        listed = f" The catalogue lists {f.output_type} as its output." if f.output_type else ""
        out.append(section("can_help", "What can it help you with?", "note", body=f"AI Compass has no recorded capabilities for this model.{listed} Read the provider's description before using it."))
    out.append(section("start", "How do you start?", "steps", items=access_steps(f, True), basis="mixed"))
    out += task_sections(f, task, "beginner")
    if f.retired:
        return out + [section("limits", "What are its limitations?", "bullets", items=limitations(f, True))]
    out.append(prompt_guidance(f))
    pair = compare_section(f, task)
    if pair:
        out.append(pair)
    if mode == "chat":
        context = ["Explain who the result is for and why you need it.",
                   "If the product lets you attach files, check which types it accepts; this record lists document support." if f.has("documents")
                   else "Paste the relevant text directly; AI Compass has no record that it accepts files.",
                   "Include facts it cannot guess, such as names, dates or your constraints.", "Never include passwords, access keys or private personal details."]
        out.append(section("context", "How do you give it background?", "bullets", items=context, basis="mixed"))
        better = ["Give clear instructions: one main task at a time.", "Show an example of the kind of result you want.", "Break a big task into smaller steps.", "Say exactly what format you want back.",
                  "Ask follow-up questions when something is unclear.", "If it misunderstood, say what was wrong and what you meant."]
    else:
        better = {"unknown": ["Test with inputs where you know the right answer.", "Change one thing at a time.", "Keep notes of what worked."],
                  "translate": ["Translate a short sample before a long document.", "Keep names and technical terms in a list and check each one.", "Ask a fluent speaker to review anything important."],
                  "creative": ["Start with a short, specific description.", "Change one detail at a time so you can see what it did.", "Keep the descriptions that gave results you liked."],
                  "speech_out": ["Test a short sample before converting a long text.", "If a word sounds wrong, rewrite it the way it should sound.", "Use punctuation to show where pauses belong."],
                  "speech_in": ["Test with a short clip first.", "Compare the transcript or translation with the audio, especially names and numbers.", "A closer microphone and a quieter room usually matter more than anything you type."],
                  "developer": ["Build the smallest working request first.", "Keep a few test inputs with the results you expect.", "Change one setting at a time and rerun your tests."]}[mode]
    out.append(section("better", "How do you get better results?", "bullets", items=better, basis="general"))
    if mode == "chat":
        follow = [{"text": "“Make it shorter and use simpler words.”"}, {"text": "“That is not what I meant. I need [what you need].”"}, {"text": "“What did you assume to get this answer?”"}]
        follow += [{"text": r["text"] if r["text"].startswith("(") else f"“{r['text']}”", "source": r["source"]} for r in refinements(f, task, 4)]
    else:
        follow = [{"text": "Compare the new result with the previous one."}, {"text": "Keep a note of the inputs that gave your best result."}] + refinements(f, task, 3)
    out.append(section("followups", "Following up and correcting it", "bullets", items=follow, basis="mixed"))
    out.append(section("avoid", "What should you avoid?", "bullets", basis="general", items=[
        "Very vague requests such as “help me with this”. Say what “this” is and what you want.", "Asking for many unrelated things at once.",
        "Assuming a result is correct because it sounds confident.", "Sharing secrets or other people's private information.",
        "Using generated content publicly before checking you are allowed to."]))
    out.append(section("limits", "What are its limitations?", "bullets", items=limitations(f, True)))
    tips = [{"text": K.F[c.family].tip, "source": K.F[c.family].label} for c in ordered_capabilities(f, task)]
    if tips:
        out.append(section("model_tips", f"Tips for what {f.name} lists", "bullets", items=tips[:8], basis="mixed"))
    ex, shown = [], covered_by_task_prompt(f, task)
    for index, (key, fam, prompt) in enumerate(featured(f, task, 3)):
        ex.append(_example(fam.label, "Start simple", prompt.starter))
        if index < 2 and key != shown:
            ex.append(_example(fam.label, "More detailed", prompt.detailed, prompt.why))
    if ex:
        out.append(section("examples", "Examples you can adapt", "examples", examples=ex, basis="mixed",
                           body="Start with the simple version. Use the detailed one when the result is not what you need. Replace the parts in [square brackets] with your own details."))
    out.append(section("verify", "Check the result before you rely on it", "bullets", basis="general", items=[
        "Check facts, numbers, names and links against a trusted source.", "Test code before using it." if f.has("coding", "ide") else "Review the whole result yourself.",
        "For health, legal or money decisions, ask a qualified person."]))
    words = [{"text": "Prompt: the request or instructions you give an AI."}, {"text": "Context: background information that helps it understand your request."},
             {"text": "Model: the AI system that produces the result."}]
    if f.access in ("api", "platform"):
        words += [{"text": "API: a way for software to send requests to a service."}, {"text": "API key: a secret code that identifies your account. Keep it private."}]
    if f.access == "weights" or f.has("open_weights"):
        words += [{"text": "Open weights: the model's files are published so it can be run on other computers. The licence says what you may do."}]
    out.append(section("words", "Words you may come across", "bullets", items=words, basis="general"))
    return out


def intermediate(f: ModelFacts, task: Optional[TaskContext]) -> List[Dict[str, Any]]:
    special = distinguishing(f)
    out = [section("overview", "Overview", "text", body=what_it_is(f), items=_description(f))]
    if special and not f.retired:
        out.append(section("distinct", "What sets it apart from a general assistant", "text", body=f"Its record lists: {', '.join(special[:6])}. Choose it when your task depends on one of these."))
    if f.capabilities or f.unrecognised_tags:
        out.append(section("capabilities", "Capabilities", "bullets", items=capability_items(f, lambda c: c.label + ": " + c.plain, _task_languages(task), ordered_capabilities(f, task))))
        if not f.retired:
            out.append(section("best_for", "Best used for", "tags", items=[_cap_first(K.F[c.family].good_for) for c in ordered_capabilities(f, task)][:6]))
    out.append(section("access", "Access", "text", body=compact_access(f)))
    out += task_sections(f, task, "intermediate")
    if not f.retired:
        techniques = [{"text": K.F[c.family].tip, "source": K.F[c.family].label} for c in ordered_capabilities(f, task)][:5]
        if techniques:
            out.append(section("techniques", "Prompting and usage techniques", "bullets", items=techniques, basis="mixed"))
        shown = covered_by_task_prompt(f, task)
        ex = [_example(fam.label, "Detailed", prompt.detailed, prompt.why) for key, fam, prompt in featured(f, task, 3) if key != shown][:2]
        if ex:
            out.append(section("examples", "More prompts for what it lists" if shown else "Detailed prompts", "examples", examples=ex, basis="mixed"))
        lines = refinements(f, task, 4)
        if lines:
            out.append(section("refine", "Refine the result", "bullets", items=lines, basis="mixed"))
    out.append(section("limits", "Limitations", "bullets", items=limitations(f, False)))
    return out


def proficient(f: ModelFacts, task: Optional[TaskContext]) -> List[Dict[str, Any]]:
    special = distinguishing(f)
    summary = f"{f.name} · {kind_label(f)} · {f.developer or f.provider}." + (f" Distinguishing: {', '.join(special[:4])}." if special else " No distinguishing capability is recorded.")
    out = [section("distinct", "At a glance", "text", body=summary)]
    if f.capabilities:
        tags = []
        for c in ordered_capabilities(f, task):
            rows = _language_rows(c, _task_languages(task))
            tags.append({"text": K.F[c.family].label, "source": BASIS_TEXT[c.basis], **({"url": c.evidence_url} if c.evidence_url else {}), **({"details": rows} if rows else {})})
        out.append(section("capabilities", "Capabilities", "tags", items=tags))
    task_part = task_sections(f, task, "proficient")
    out += task_part
    if not f.retired:
        usage = [{"text": compact_access(f)}] + [{"text": K.F[c.family].technique, "source": K.F[c.family].label} for c in ordered_capabilities(f, task)][:3]
        out.append(section("usage", "Usage", "bullets", items=usage, basis="mixed"))
        if not any(s["id"] == "task_prompt" for s in task_part):                       # exactly one template at this level
            ex = [_example(fam.label, "High control", prompt.pro) for _, fam, prompt in featured(f, task, 1)]
            if ex:
                out.append(section("examples", "Template", "examples", examples=ex, basis="mixed"))
    constraints = limitations(f, False)
    out.append(section("limits", "Constraints", "bullets", items=constraints[:5]))
    return out


BUILDERS = {"beginner": beginner, "intermediate": intermediate, "proficient": proficient}


def build(f: ModelFacts, level: str, task: Optional[TaskContext] = None) -> Dict[str, Any]:
    sections = BUILDERS[level](f, task)
    completeness = "detailed" if len(f.capabilities) >= 2 or (f.capabilities and f.capabilities[0].basis == DOCUMENTED) else "limited"
    return {
        "model": {"model_id": f.model_id, "name": f.name, "provider": f.provider, "developer": f.developer, "family": f.family, "kind": kind_label(f), "access": f.access,
                  "url": f.url, "url_label": f.url_label, "endpoint_id": f.endpoint_id, "retired": f.retired, "deprecated": f.deprecated,
                  "input_types": f.input_types, "input_types_basis": BASIS_TEXT.get(f.input_types_basis) if f.input_types_basis else None},
        "familiarity": level,
        "task": {"kind": task.kind, "label": task.label} if task else None,
        "completeness": completeness,
        "completeness_note": None if completeness == "detailed" else "AI Compass holds limited information about this model, so this tutorial is deliberately conservative.",
        "sections": sections,
        "sources": f.sources,
        "generated_by": "composed from AI Compass model records; no AI-generated text",
    }


def minimal(model_id: str, provider: Optional[str], level: str) -> Dict[str, Any]:
    """When there is no record at all, or composing failed: say so, and give only advice that is true of any model."""
    name = model_id.removeprefix("eco/")
    return {
        "model": {"model_id": model_id, "name": name, "provider": provider, "developer": None, "family": None, "kind": "model", "access": None, "url": None, "url_label": None,
                  "endpoint_id": None, "retired": False, "deprecated": False, "input_types": [], "input_types_basis": None},
        "familiarity": level, "task": None, "completeness": "fallback",
        "completeness_note": "AI Compass could not load a record for this model, so nothing below is specific to it. Check the provider's official documentation.",
        "sections": [
            section("start", "Before you start", "steps", basis="general", items=[f"Find the official page for {name}" + (f" from {provider}" if provider else "") + ".",
                    "Check what it accepts, what it costs and how your data is handled.", "Try a small, low-risk task first."]),
            section("general", "General guidance (not specific to this model)", "bullets", basis="general",
                    items=["State the task, context, constraints and desired output.", "Verify important results independently.", "Do not share passwords, keys or private data."][: 3 if level != "proficient" else 2]),
        ],
        "sources": [], "generated_by": "general fallback guidance",
    }
