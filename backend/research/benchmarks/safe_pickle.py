"""Loading an untrusted pickle without running what it asks for.

A pickle is a program: loading it normally can execute any function it names. ``scan`` lists every global the file would import without loading it;
``load`` uses an unpickler that resolves ONLY the exact data-type constructors on the allow-list and refuses everything else.
"""
from __future__ import annotations

import io
import pickle
import pickletools
from typing import Any, Set, Tuple

ALLOWED: Set[Tuple[str, str]] = {
    ("builtins", "slice"), ("builtins", "range"), ("builtins", "set"), ("builtins", "frozenset"),
    ("copyreg", "_reconstructor"), ("builtins", "object"),
    ("numpy", "ndarray"), ("numpy", "dtype"),
    ("numpy.core.multiarray", "_reconstruct"), ("numpy.core.multiarray", "scalar"), ("numpy._core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "scalar"),
    ("numpy.core.numeric", "_frombuffer"), ("numpy._core.numeric", "_frombuffer"),
    ("pandas.core.frame", "DataFrame"), ("pandas.core.series", "Series"),
    ("pandas.core.internals.managers", "BlockManager"), ("pandas.core.internals.managers", "SingleBlockManager"),
    ("pandas.core.internals.blocks", "new_block"), ("pandas._libs.internals", "_unpickle_block"),
    ("pandas.core.indexes.base", "_new_Index"), ("pandas.core.indexes.base", "Index"), ("pandas.core.indexes.range", "RangeIndex"),
    ("pandas.core.indexes.numeric", "Int64Index"), ("pandas.core.indexes.multi", "MultiIndex"),
    ("pandas.core.arrays.categorical", "Categorical"), ("pandas.core.dtypes.dtypes", "CategoricalDtype"),
}


def scan(path) -> Set[Tuple[str, str]]:
    """Every (module, name) the pickle would import, read from its opcodes. Nothing is executed."""
    found: Set[Tuple[str, str]] = set()
    strings: list = []
    memo: dict = {}
    with open(path, "rb") as f:
        for op, arg, _pos in pickletools.genops(f):
            if op.name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8"):
                strings.append(arg)
            elif op.name == "MEMOIZE":
                if strings:
                    memo[len(memo)] = strings[-1]
                else:
                    memo[len(memo)] = None
            elif op.name in ("BINGET", "LONG_BINGET") and isinstance(memo.get(arg), str):
                strings.append(memo[arg])
            elif op.name == "GLOBAL":
                module, name = arg.split(" ", 1)
                found.add((module, name))
            elif op.name == "STACK_GLOBAL":
                found.add((strings[-2], strings[-1]) if len(strings) >= 2 else ("?", "?"))
            if len(strings) > 8:
                del strings[:-4]
    return found


class _Restricted(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if (module, name) not in ALLOWED:
            raise pickle.UnpicklingError(f"refused global {module}.{name}: not on the data-type allow-list")
        if module.startswith("numpy.core"):
            module = module.replace("numpy.core", "numpy._core") if _has("numpy._core") else module
        return super().find_class(module, name)


def _has(module: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(module) is not None


def load(path) -> Any:
    with open(path, "rb") as f:
        return _Restricted(io.BufferedReader(f)).load()
