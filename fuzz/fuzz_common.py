"""Shared utilities for PythonAtheris harnesses in ``fuzz/``.

All harnesses split pure-Python property checks (``check_*(data: bytes)``) from
``atheris.Setup`` / ``atheris.Fuzz`` so the exact same property checks and seed
corpora run deterministically in ``pytest tests/test_fuzz_corpus.py`` on any OS,
while Linux CI/local fuzz runs execute libFuzzer via Atheris.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, TypeVar

ROOT = Path(__file__).resolve().parent.parent
FUZZ_DIR = Path(__file__).resolve().parent

for pkg in ("a11y-lint", "a11y-ci", "a11y-assist"):
    pkg_dir = str(ROOT / "src" / pkg)
    if pkg_dir not in sys.path:
        sys.path.insert(0, pkg_dir)

try:  # Atheris ships Linux wheels only; stay importable on Windows/macOS.
    import atheris
except ImportError:  # pragma: no cover - exercised on Windows / macOS
    atheris = None  # type: ignore[assignment]

T = TypeVar("T")


class FallbackFuzzedDataProvider:
    """Deterministic subset of ``atheris.FuzzedDataProvider`` for non-Atheris runs."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def remaining_bytes(self) -> int:
        return max(0, len(self._data) - self._pos)

    def ConsumeBytes(self, count: int) -> bytes:
        if count <= 0 or self._pos >= len(self._data):
            return b""
        chunk = self._data[self._pos : self._pos + count]
        self._pos += len(chunk)
        return chunk

    def ConsumeRemainingBytes(self) -> bytes:
        return self.ConsumeBytes(self.remaining_bytes())

    def ConsumeIntInRange(self, min_val: int, max_val: int) -> int:
        if min_val >= max_val:
            return min_val
        span = max_val - min_val + 1
        nbytes = max(1, (span.bit_length() + 7) // 8)
        raw = int.from_bytes(self.ConsumeBytes(nbytes), "little")
        return min_val + (raw % span)

    def ConsumeBool(self) -> bool:
        return self.ConsumeIntInRange(0, 1) == 1

    def PickValueInList(self, seq: Sequence[T]) -> T:
        return seq[self.ConsumeIntInRange(0, len(seq) - 1)]

    def ConsumeUnicode(self, max_bytes: int) -> str:
        return self.ConsumeBytes(max_bytes).decode("utf-8", errors="replace")

    def ConsumeUnicodeNoSurrogates(self, max_bytes: int) -> str:
        text = self.ConsumeUnicode(max_bytes)
        return "".join(ch for ch in text if not (0xD800 <= ord(ch) <= 0xDFFF))


def instrument(enabled: bool) -> contextlib.AbstractContextManager[Any]:
    """Instrument workspace Python packages only when running as a fuzzer."""
    if enabled and atheris is not None:
        return atheris.instrument_imports(include=["a11y_lint", "a11y_ci", "a11y_assist"])
    return contextlib.nullcontext()


def iter_corpus_seeds(subdir: str) -> Iterator[Path]:
    """Yield sorted seed files in ``fuzz/corpus/<subdir>/``."""
    corpus_dir = FUZZ_DIR / "corpus" / subdir
    if not corpus_dir.is_dir():
        return
    for path in sorted(corpus_dir.iterdir()):
        if path.is_file() and not path.name.startswith("."):
            yield path
