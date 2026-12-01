"""What each Epoch benchmark measures, as AI Compass reads it. Epoch's files give no category, so this is OUR reading of each benchmark's name and Epoch's page,
used only to summarise coverage. It never decides what becomes evidence: that is the declared benchmark per task type in ``model_intel/epoch.py``."""
CATEGORY = {}
for category, names in {
    "coding": "SWE-Bench verified|MirrorCode|Aider polyglot|SciCode|GSO-Bench|Terminal Bench|CursorBench|DeepSWE|FrontierCode|FrontierSWE|ALE-Bench|AlgoTune|WebDev Arena|CadEval|Berkeley Function Calling Leaderboard|SWE-bench Pro",
    "math": "GSM8K|MATH level 5|OTIS Mock AIME 2024-2025|FrontierMath-2025-02-28-Private|FrontierMath-Tier-4-2025-07-01-Private|FrontierMath-Tiers-1-3-v2-Private|FrontierMath-Tier-4-v2-Private|FrontierMath-Erdos|ProofBench",
    "reasoning and knowledge": "GPQA diamond|MMLU|BBH|ARC-AGI|ARC-AGI-2|ARC AI2|HellaSwag|PIQA|Winogrande|OpenBookQA|BoolQ|CSQA2|ANLI|SuperGLUE|LAMBADA|HLE|SimpleBench|ScienceQA|LiveBench|SimpleQA Verified|CritPt|EnigmaEval|Chess Puzzles|Mystery Game Puzzles|EBR-bench|Fiction.LiveBench|Lech Mazur Writing|TriviaQA|GraphWalks|DTBench|LMCA|CL-bench|CL-bench Life|Surface Evolver Bench|WeirdML|WeirdML v3|DeepResearch Bench|ForecastBench",
    "agents and computer use": "OSWorld|OSWorld 2.0|APEX-Agents|The Agent Company|Vending-Bench 2|METR|METR Time Horizons|Remote Labor Index|GDPval|GDP.pdf|PostTrainBench|Balrog|SpireClimb|SpireClimb (Slay the Spire 1, Ascension 20 Heart)|SpireClimb (Slay the Spire 2, Ascension 10)|Furniture Assembly|TextQuests|GBAEval|HealthBench Professional|Blueprint-Bench 2",
    "vision and video": "VPCT|VideoMME|GeoBench|MindCube|SpatialViz-Bench",
    "offensive security (not a safety score)": "Cybench|ExploitBench|BTF-3",
}.items():
    for n in names.split("|"):
        CATEGORY[n] = category
CATEGORY["SpireClimb (Slay the Spire 1, Ascension 20 Heart)"] = "agents and computer use"


_LOWER = {k.lower(): v for k, v in CATEGORY.items()}


def category_of(benchmark: str) -> str:
    return _LOWER.get(benchmark.lower(), "not categorised")
