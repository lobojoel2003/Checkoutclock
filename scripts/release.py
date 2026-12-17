#!/usr/bin/env python3
"""Release helpers: keep versions in step and pull notes out of CHANGELOG.md.

python scripts/release.py check                # versions agree and CHANGELOG has an entry
python scripts/release.py check --tag v0.1.0   # ...and the tag matches
python scripts/release.py notes 0.1.0          # print that version's CHANGELOG section
python scripts/release.py bump 0.2.0           # set both packages to 0.2.0 and open the CHANGELOG entry
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILES = [
    ROOT / "src" / "checkoutclock" / "__init__.py",
    ROOT / "importers" / "src" / "checkoutclock_importers" / "__init__.py",
]
APP_PYPROJECT = ROOT / "pyproject.toml"
DOCKERFILE = ROOT / "Dockerfile"
CHANGELOG = ROOT / "CHANGELOG.md"
REPO_URL = "https://github.com/lobojoel2003/Checkoutclock"
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")
VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.MULTILINE)
DEP_PIN = re.compile(r'"checkoutclock-importers\[xlsx\]>=[^"]+"')
DOCKER_ARG = re.compile(r"^ARG VERSION=(\S+)$", re.MULTILINE)


def read_versions() -> dict[Path, str]:
    versions = {}
    for path in VERSION_FILES:
        match = VERSION_LINE.search(path.read_text(encoding="utf-8"))
        if not match:
            sys.exit(f"no __version__ in {path}")
        versions[path] = match.group(1)
    return versions


def changelog_section(version: str) -> str | None:
    text = CHANGELOG.read_text(encoding="utf-8")
    match = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", text, re.S | re.M)
    return match.group(1).strip() if match else None


def read_previous_release(changelog: str) -> str | None:
    """The newest version that already has a section (the one being released follows it)."""
    match = re.search(r"^## \[(\d+\.\d+\.\d+[^\]]*)\]", changelog, re.M)
    return match.group(1) if match else None


def dependency_range(version: str) -> str:
    major, minor, *_ = SEMVER.match(version).groups()  # type: ignore[union-attr]
    if major == "0":
        return f">={major}.{minor},<{major}.{int(minor) + 1}"
    return f">={major}.{minor},<{int(major) + 1}"


def cmd_check(args: argparse.Namespace) -> int:
    versions = read_versions()
    unique = set(versions.values())
    if len(unique) != 1:
        for path, version in versions.items():
            print(f"{path.relative_to(ROOT)}: {version}", file=sys.stderr)
        print("error: package versions differ", file=sys.stderr)
        return 1
    version = unique.pop()
    if not SEMVER.match(version):
        print(f"error: {version} is not a semantic version", file=sys.stderr)
        return 1
    if args.tag and args.tag.removeprefix("v") != version:
        print(f"error: tag {args.tag} does not match version {version}", file=sys.stderr)
        return 1
    expected_pin = f'"checkoutclock-importers[xlsx]{dependency_range(version)}"'
    if expected_pin not in APP_PYPROJECT.read_text(encoding="utf-8"):
        print(f"error: pyproject.toml should depend on {expected_pin}", file=sys.stderr)
        return 1
    docker = DOCKER_ARG.search(DOCKERFILE.read_text(encoding="utf-8"))
    if not docker or docker.group(1) != version:
        print(f"error: Dockerfile should say ARG VERSION={version}", file=sys.stderr)
        return 1
    if changelog_section(version) is None:
        print(f"error: CHANGELOG.md has no '## [{version}]' section", file=sys.stderr)
        return 1
    print(f"ok: version {version}")
    return 0


def cmd_notes(args: argparse.Namespace) -> int:
    section = changelog_section(args.version.removeprefix("v"))
    if section is None:
        print(f"error: CHANGELOG.md has no section for {args.version}", file=sys.stderr)
        return 1
    print(section)
    return 0


def cmd_bump(args: argparse.Namespace) -> int:
    version = args.version.removeprefix("v")
    if not SEMVER.match(version):
        print(f"error: {version} is not a semantic version", file=sys.stderr)
        return 1
    for path in VERSION_FILES:
        text = path.read_text(encoding="utf-8")
        path.write_text(VERSION_LINE.sub(f'__version__ = "{version}"', text), encoding="utf-8")
    text = APP_PYPROJECT.read_text(encoding="utf-8")
    APP_PYPROJECT.write_text(
        DEP_PIN.sub(f'"checkoutclock-importers[xlsx]{dependency_range(version)}"', text), encoding="utf-8"
    )
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    DOCKERFILE.write_text(DOCKER_ARG.sub(f"ARG VERSION={version}", dockerfile), encoding="utf-8")
    changelog = CHANGELOG.read_text(encoding="utf-8")
    if changelog_section(version) is None:
        previous = read_previous_release(changelog)
        today = dt.date.today().isoformat()
        changelog = changelog.replace("## [Unreleased]\n", f"## [Unreleased]\n\n## [{version}] - {today}\n", 1)
        changelog = re.sub(
            r"^\[Unreleased\]: .*$", f"[Unreleased]: {REPO_URL}/compare/v{version}...HEAD", changelog, flags=re.M
        )
        link = f"[{version}]: {REPO_URL}/compare/v{previous}...v{version}" if previous else ""
        if link:
            changelog = re.sub(r"^(\[Unreleased\]: .*)$", rf"\1\n{link}", changelog, count=1, flags=re.M)
        CHANGELOG.write_text(changelog, encoding="utf-8")
    print(f"bumped to {version}; review CHANGELOG.md, run `uv lock`, commit, then tag v{version}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("--tag")
    check.set_defaults(func=cmd_check)
    notes = sub.add_parser("notes")
    notes.add_argument("version")
    notes.set_defaults(func=cmd_notes)
    bump = sub.add_parser("bump")
    bump.add_argument("version")
    bump.set_defaults(func=cmd_bump)
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
