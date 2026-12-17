#!/usr/bin/env python3
"""Write src/checkoutclock/_build.json so wheels and images know their build number and commit.

Values come from the arguments, else from the GitHub Actions environment
(GITHUB_RUN_NUMBER, GITHUB_SHA), else from git. Run before `uv build` or `docker build`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src" / "checkoutclock" / "_build.json"


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-number", default=os.environ.get("GITHUB_RUN_NUMBER", ""))
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--built-at", default="")
    args = parser.parse_args()
    info = {
        "build_number": args.build_number or "dev",
        "commit": args.commit or git_commit(),
        "built_at": args.built_at or dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    TARGET.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}: {info}")


if __name__ == "__main__":
    main()
