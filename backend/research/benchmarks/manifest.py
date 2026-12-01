"""The datasets this study uses: official source, pinned revision, files, licence facts and why anything is left out.

Revisions are pinned so a re-run fetches the same bytes. Checksums are the ones the host publishes for each large file (LFS SHA-256); smaller files are
checksummed on first retrieval and verified afterwards. Licence fields record only what the source states: "not stated" is not permission.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data"        # research/data (git-ignored)
RAW, PROCESSED, EVALUATION = ROOT / "raw", ROOT / "processed", ROOT / "evaluation"
HF = "https://huggingface.co/datasets/{repo}/resolve/{revision}/{path}"

DATASETS = {
    "routerbench": {
        "repo": "withmartian/routerbench", "revision": "784021482c3f",
        "files": ["README.md", "routerbench_0shot.pkl", "routerbench_5shot.pkl", "routerbench_raw.pkl"], "excluded": {},
        "paper": "RouterBench: A Benchmark for Multi-LLM Routing System", "authors": "Hu, Bieker, Li, Jiang, Keigwin, Ranganath, Keutzer, Upadhyay", "year": 2024,
        "arxiv": "2403.12031", "code": "https://github.com/withmartian/routerbench",
        "data_license": "not stated on the dataset card (the code repository is MIT; the prompts come from third-party benchmarks with their own terms)",
        "citation": "Q. J. Hu et al., RouterBench: A benchmark for multi-LLM routing system, arXiv:2403.12031, 2024."},
    "llmrouterbench": {
        "repo": "NPULH/LLMRouterBench", "revision": "b95870f9e60c", "files": ["download.md", "LICENSE", "bench-release.tar.gz"], "excluded": {},
        "paper": "LLMRouterBench: A Massive Benchmark and Unified Framework for LLM Routing", "authors": "Li, Zhang, Guo, Wang, Tang, Zhang, Chen, Qi, Ye, Bai, Wang, Hu", "year": 2026,
        "arxiv": "2601.07206", "code": "https://github.com/ynulihao/LLMRouterBench",
        "data_license": "MIT (LICENSE file in the dataset repository; the underlying benchmark questions have their own terms)",
        "citation": "H. Li et al., LLMRouterBench: A massive benchmark and unified framework for LLM routing, Findings of ACL 2026, arXiv:2601.07206.",
        # the authors' own run configuration: the only first-party statement of which API model id each result file came from
        "code_files": {"repo": "ynulihao/LLMRouterBench", "commit": "811df08b1b37646064eeb8cb6acfd498bf99885a",
                       "paths": ["config/data_collector_proprietary_model_config.yaml", "config/data_collector_small_model_config.yaml"]}},
    "xroutebench": {
        "repo": "ulab-ai/xRouteBench", "revision": "ea4b6e1b29d9", "files": "all", "excluded": {},
        "paper": "LLMRouter: Unified Infrastructure for Developing, Evaluating, and Deploying LLM Routers", "authors": "Feng, Yu, Zhang, Dai, Yuan, Lei, Zhang, Zhu, Yue, Xuan, Liu, You", "year": 2026,
        "arxiv": "2608.06867", "code": "https://github.com/ulab-uiuc/LLMRouter", "data_license": "not stated on the dataset card",
        "citation": "T. Feng et al., LLMRouter: Unified infrastructure for developing, evaluating, and deploying LLM routers, arXiv:2608.06867, 2026."},
    "personaroute": {
        "repo": "ulab-ai/PersonaRoute-Bench", "revision": "c3d47ac12011",
        "files": ["README.md", "LLM_Descriptions_v1.json", "LLM_Descriptions_v2.json", "raw/unified_qa_data.csv", "raw/llm_judge_results.csv", "raw/router_data.csv", "raw/router_data_v2.csv",
                  "router_user_val_data_v1.csv", "router_user_val_data_v2.csv"],
        "excluded": {"*_large.csv (6 files, about 90 GB) and raw/llm_judge_results_large.csv": "does not fit on disk (92 GB free); per the dataset card they replay the same 240 questions and 10 models under 1,000 simulated user settings",
                     "router_user_{data,train,test}_data_v[12].csv (about 1.3 GB)": "further simulated-user rows over the same questions; the raw files and one split suffice to audit the data, which is not used as evidence",
                     "*.pkl embeddings, .idea/": "not needed; pickle files are not loaded"},
        "paper": "PersonalizedRouter: Personalized LLM Routing via Graph-based User Preference Modeling", "authors": "Dai, Feng, You", "year": 2025, "arxiv": "2511.16883",
        "code": "https://github.com/ulab-uiuc/PersonalizedRouter", "data_license": "Apache-2.0 (dataset card)",
        "citation": "Z. Dai, T. Feng, J. You, PersonalizedRouter: Personalized LLM routing via graph-based user preference modeling, TMLR 2025, arXiv:2511.16883."},
}

UNAVAILABLE = {
    "model-sat": {"paper": "Capability Instruction Tuning: A New Paradigm for Dynamic LLM Routing (Zhang, Zhan, Ye), arXiv:2502.17282",
                  "checked": "2026-12-01", "reason": "The repository the paper links (github.com/Now-Join-Us/CIT-LLM-Routing) returns Not Found; no official data release was located."},
}
NOT_PURSUED = {"routerarena": "Not among the requested datasets (RouteWorks/RouterArena is a question set for testing routers; it was not downloaded)."}
