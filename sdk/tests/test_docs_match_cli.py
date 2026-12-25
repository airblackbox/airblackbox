"""Commands and flags shown in the docs must exist.

Docs once described dozens of commands nobody had built. This reads every
``air-blackbox ...`` example and checks it against the real CLI.
"""

import pathlib
import re

import click
import pytest

from air_blackbox.cli import main

REPO = pathlib.Path(__file__).resolve().parents[2]
DOCS = [p for p in [*REPO.glob("*.md"), REPO / "sdk" / "README.md", REPO / "js" / "README.md",
                    *REPO.glob("docs/*.md"), *REPO.glob("docs/guides/*.md"), *REPO.glob(".github/**/*.md"),
                    *REPO.glob("plugin/**/*.md")]
        if p.exists() and p.name != "CHANGELOG.md"]

#: A command at the start of a line, after a prompt, or opening inline code.
EXAMPLE = re.compile(r"(?:^\s*(?:- run: |\$ )?|`)air-blackbox((?: [^`|&;#\n]*)?)", re.MULTILINE)


def problems(text):
    # Join shell lines continued with a backslash.
    text = re.sub(r"\\\n\s*", " ", text)
    for match in EXAMPLE.finditer(text):
        words = match.group(1).split()
        if not words or not re.fullmatch(r"-?-?[a-z][a-z-]*", words[0]):
            continue
        command = main
        while isinstance(command, click.Group) and words and not words[0].startswith("-"):
            if words[0] not in command.commands:
                yield f"no such command: air-blackbox {' '.join(words)}"
                break
            command = command.commands[words.pop(0)]
        else:
            known = {o for p in command.params for o in p.opts + p.secondary_opts} | {"--help", "--version"}
            for word in words:
                flag = word.split("=")[0]
                if re.fullmatch(r"--[a-z][a-z-]+|-[a-z]", flag) and flag not in known:
                    yield f"no such option: air-blackbox {command.name} {flag}"


@pytest.mark.parametrize("path", DOCS, ids=lambda p: str(p.relative_to(REPO)))
def test_documented_commands_exist(path):
    assert list(problems(path.read_text(encoding="utf-8"))) == []


def test_the_check_notices_invented_commands():
    assert list(problems("```\nair-blackbox teleport --now\n```"))
    assert list(problems("run `air-blackbox comply --make-coffee`"))
    assert not list(problems("run `air-blackbox comply --scan . -v`"))


@pytest.mark.parametrize("path", DOCS, ids=lambda p: str(p.relative_to(REPO)))
def test_relative_links_resolve(path):
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    missing = [link for link in re.findall(r"\]\(([^)\s]+)\)", text)
               if not re.match(r"[a-z]+:|#", link) and not (path.parent / link.split("#")[0]).exists()]
    assert missing == []
