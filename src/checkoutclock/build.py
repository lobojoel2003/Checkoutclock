"""Version and build metadata shown in the footer, /healthz and the Docker image."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from checkoutclock import __version__

BUILD_FILE = Path(__file__).with_name("_build.json")


@dataclass(frozen=True)
class BuildInfo:
    version: str
    build_number: str
    commit: str
    built_at: str

    @property
    def short_commit(self) -> str:
        return self.commit[:7]

    @property
    def label(self) -> str:
        """``0.1.0 (build 42, 1a2b3c4)`` or ``0.1.0 (dev)``."""
        if self.build_number == "dev":
            return f"{self.version} (dev)"
        parts = [f"build {self.build_number}"]
        if self.commit:
            parts.append(self.short_commit)
        return f"{self.version} ({', '.join(parts)})"

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@lru_cache(maxsize=1)
def build_info() -> BuildInfo:
    """Read build metadata from the environment first, then ``_build.json`` written in CI."""
    data: dict[str, str] = {}
    if BUILD_FILE.exists():
        try:
            data = json.loads(BUILD_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    return BuildInfo(
        version=__version__,
        build_number=os.environ.get("CHECKOUTCLOCK_BUILD_NUMBER") or str(data.get("build_number") or "dev"),
        commit=os.environ.get("CHECKOUTCLOCK_GIT_SHA") or str(data.get("commit") or ""),
        built_at=os.environ.get("CHECKOUTCLOCK_BUILT_AT") or str(data.get("built_at") or ""),
    )
