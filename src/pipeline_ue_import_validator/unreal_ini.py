"""Read the Interchange pipeline stacks from the text of ``DefaultEngine.ini``.

The format follows ``BaseEngine.ini`` of UE 5.1. Anything unexpected raises ValueError: a stack
that is skipped silently would look protected.
"""

import re
from pathlib import Path
from typing import TypeAlias

_SECTION = "[/script/interchangeengine.interchangeprojectsettings]"
_TOKEN = re.compile(r'\s*(?:([(),=])|"((?:[^"\\]|\\.)*)"|([^\s(),="]+))')
Value: TypeAlias = "str | list[tuple[str | None, Value]]"  # a list holds fields or items


def read_settings(path: Path) -> dict[str, str]:
    """Return the Interchange section with lowercase keys, or nothing if it cannot be read.

    Names are not case-sensitive and later values replace earlier ones, as in the engine. A key
    that is edited with an operator such as ``+`` or ``!`` becomes empty, which never parses.
    """
    try:
        data = path.read_bytes()
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        text = data.decode("utf-16" if utf16 else "utf-8-sig")
    except (OSError, UnicodeError):
        return {}
    values: dict[str, str] = {}
    inside = False
    for line in map(str.strip, text.splitlines()):
        if line.startswith("["):
            inside = line.lower().startswith(_SECTION)  # a comment may follow
        elif inside and "=" in line:
            key, _, value = line.partition("=")
            name = key.strip().lower()
            plain = name.lstrip("+-.!@*^~")
            values[plain] = value if plain == name else ""
    return values


def _tokens(text: str) -> list[tuple[str, str]]:
    """Split a value into punctuation and texts."""
    found, position = [], 0
    text = text.rstrip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if match is None:
            raise ValueError(f"unexpected text at {position}")
        mark, quoted, bare = match.groups()
        found.append(("mark", mark) if mark else ("text", bare if quoted is None else quoted))
        position = match.end()
    return found


def _parse(text: str) -> Value:
    tokens = [*_tokens(text), ("end", "")]
    position = 0

    def take() -> tuple[str, str]:
        nonlocal position
        position += 1
        return tokens[position - 1]

    def value() -> Value:
        kind, content = take()
        if kind == "text":
            return content
        if content != "(":
            raise ValueError(f"unexpected {content!r}")
        items: list[tuple[str | None, Value]] = []
        if tokens[position] == ("mark", ")"):
            take()
            return items
        while True:
            key = None
            if tokens[position][0] == "text" and tokens[position + 1] == ("mark", "="):
                key = take()[1].lower()
                take()
            items.append((key, value()))
            _, separator = take()
            if separator == ")":
                return items
            if separator != ",":
                raise ValueError(f"unexpected {separator!r}")

    result = value()
    if take()[0] != "end":
        raise ValueError("text after the value")
    return result


def _pipeline_lists(value: Value) -> list[list[str]]:
    """Return the list of pipelines of a stack, then those that it keeps for single translators.

    A missing list counts as empty, because the engine can leave out members with default values.
    """
    if isinstance(value, str):
        raise ValueError("expected fields in parentheses")
    own: list[str] = []
    nested: list[list[str]] = []
    for key, item in value:
        if key != "pipelines":
            if not isinstance(item, str):
                for _, entry in item:
                    if not isinstance(entry, str):
                        nested += _pipeline_lists(entry)
        elif isinstance(item, str):
            raise ValueError("Pipelines is not a list")
        else:
            own = [path for name, path in item if name is None and isinstance(path, str)]
            if len(own) != len(item):
                raise ValueError("Pipelines contains something else than paths")
    return [own, *nested]


def pipeline_stacks(text: str) -> list[tuple[str, list[list[str]]]]:
    """Return each stack name with its lists of pipelines; raise ValueError if anything is odd."""
    settings = _parse(text)
    if isinstance(settings, str):
        raise ValueError("expected fields in parentheses")
    stacks = [value for key, value in settings if key == "pipelinestacks"]
    if len(stacks) != 1 or not stacks[0] or isinstance(stacks[0], str):
        raise ValueError("expected one list of pipeline stacks")
    found = []
    for _, entry in stacks[0]:
        if isinstance(entry, str) or len(entry) != 2 or not isinstance(entry[0][1], str):
            raise ValueError("expected a name and a stack")
        found.append((entry[0][1], _pipeline_lists(entry[1][1])))
    return found
