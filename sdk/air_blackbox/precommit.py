"""The pre-commit gate: `air-blackbox-comply-strict`.

Compares the project as it would be committed with the last commit, and exits
1 if the commit makes compliance worse. Problems that were already there do
not block: a gate that fails every commit gets switched off. Used by the hooks
in .pre-commit-hooks.yaml.
"""

import argparse
import os
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

from rich.console import Console
from rich.markup import escape

_RANK = {"pass": 0, "warn": 1, "fail": 2}


def _git(*args: str, env: Optional[dict] = None) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True, text=True, env=env)


def _checks(path: str) -> Dict[str, dict]:
    """Every rule-based check on a project, by name."""
    from air_blackbox.compliance.engine import run_all_checks
    from air_blackbox.gateway_client import GatewayStatus

    # An empty status leaves out what happened at runtime on this machine: a
    # commit is judged by its code.
    articles, *_ = run_all_checks(GatewayStatus(), path)
    return {check["name"]: check for article in articles for check in article["checks"]}


def scan_commit() -> Tuple[Dict[str, dict], Dict[str, dict]]:
    """The checks before and after the staged change. Files are taken from
    git, so edits that are not staged have no effect."""
    with tempfile.TemporaryDirectory(prefix="air-precommit-") as tmp:
        before, after = os.path.join(tmp, "before"), os.path.join(tmp, "after")
        os.makedirs(before)
        os.makedirs(after)
        head_index = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "head-index")}
        _git("read-tree", "HEAD", env=head_index)
        _git("checkout-index", "--all", f"--prefix={before}/", env=head_index)
        _git("checkout-index", "--all", f"--prefix={after}/")
        return _checks(before), _checks(after)


def worsened(before: Dict[str, dict], after: Dict[str, dict], strict: bool = False) -> List[dict]:
    """Checks this commit breaks: those that now fail and did not before. With
    strict, also those that went from passing to a warning. A check that did
    not apply before counts as passing."""
    limit = 1 if strict else 2
    found = []
    for name, check in after.items():
        old = _RANK.get(before.get(name, {}).get("status", "pass"), 0)
        new = _RANK.get(check["status"], 0)
        if new >= limit and new > old:
            found.append(check)
    return found


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="air-blackbox-comply-strict",
        description="Exit 1 if the staged change makes a compliance check fail that did not fail before. "
                    "To check a whole project instead: air-blackbox comply --scan . --fail-on fail")
    parser.add_argument("--strict", action="store_true", help="also block when a check gets a new warning")
    # Accepted so older pre-commit configurations still run: every scan
    # includes these checks and covers the whole project.
    parser.add_argument("--gdpr", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--bias", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("files", nargs="*", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    console = Console(stderr=True, highlight=False)

    try:
        inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if inside.returncode != 0:
            console.print("[red]Not inside a git repository, so there is no commit to check.[/]")
            return 2
        if subprocess.run(["git", "rev-parse", "--verify", "HEAD"], capture_output=True).returncode != 0:
            return 0  # the first commit: nothing it could make worse
        os.chdir(inside.stdout.strip())
        before, after = scan_commit()
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or exc
        console.print(f"[red]Could not read the staged files:[/] {escape(str(detail).strip())}")
        return 2

    checks = worsened(before, after, args.strict)
    if not checks:
        return 0
    console.print(f"[red]Commit blocked: it makes {len(checks)} compliance check(s) worse.[/]")
    for check in checks:
        console.print(f"  {check['status'].upper()}  {escape(check['name'])}: {escape(check['evidence'])}")
        if check.get("fix_hint"):
            console.print(f"        Fix: {escape(check['fix_hint'])}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
