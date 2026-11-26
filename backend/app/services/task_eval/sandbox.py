"""Runs model-written code. It is UNTRUSTED: it runs only inside the macOS sandbox (no network; writes only to a throwaway directory; no reading the home
directory), with an empty environment, isolated Python, CPU/file limits and a wall-clock timeout. Without that sandbox the evaluation is refused, not run."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def available() -> bool:
    return sys.platform == "darwin" and shutil.which("sandbox-exec") is not None


def _profile(work: str) -> str:
    home = os.path.realpath(os.path.expanduser("~"))
    runtime = [os.path.realpath(p) for p in (sys.base_prefix,)]
    allow_runtime = "".join(f'(allow file-read* (subpath "{p}"))' for p in runtime)
    return (f'(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath "{work}"))'
            f'(deny file-read* (subpath "{home}"))(deny file-read* (subpath "/private/tmp"))(allow file-read* (subpath "{work}")){allow_runtime}'
            '(deny process-fork)')


def extract_code(output: str) -> str:
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", output or "", re.DOTALL | re.IGNORECASE)
    return blocks[-1] if blocks else (output or "")


def run_tests(code: str, tests: str, timeout: float = 10.0) -> bool:
    if not available():
        raise RuntimeError("no sandbox available")
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.realpath(tmp)
        # the marker is only written when every assertion completed, so exiting early (sys.exit(0)) does not count as a pass
        Path(work, "case.py").write_text(f"{code}\n\n{tests}\nopen('passed', 'w').write('1')\n", encoding="utf-8")
        interpreter = os.path.realpath(getattr(sys, "_base_executable", sys.executable))
        limits = "import resource,runpy;resource.setrlimit(resource.RLIMIT_CPU,(5,5));resource.setrlimit(resource.RLIMIT_FSIZE,(1<<20,1<<20));runpy.run_path('case.py')"
        try:
            done = subprocess.run(["sandbox-exec", "-p", _profile(work), interpreter, "-I", "-S", "-c", limits], cwd=work, env={}, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False
        return done.returncode == 0 and Path(work, "passed").exists()
