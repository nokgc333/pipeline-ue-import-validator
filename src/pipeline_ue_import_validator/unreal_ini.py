"""Read and change the Interchange pipeline stacks in the text of ``DefaultEngine.ini``.

The format follows ``BaseEngine.ini`` of UE 5.1. Anything unexpected raises ValueError: a stack
that is skipped silently would look protected.
"""

import codecs
import re
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import TypeAlias

SECTION = "[/Script/InterchangeEngine.InterchangeProjectSettings]"
_SECTION = SECTION.lower()
_OPERATORS = "+-.!@*^~"
_ENCODINGS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
_TOKEN = re.compile(r'\s*(?:([(),=])|"((?:[^"\\]|\\.)*)"|([^\s(),="]+))')
Value: TypeAlias = "str | list[tuple[str | None, Value]]"  # a list holds fields or items


def read_settings(path: Path) -> dict[str, str]:
    """Return the Interchange section with lowercase keys, or nothing if it cannot be read.

    Names are not case-sensitive and later values replace earlier ones, as in the engine. A key
    that is edited with an operator such as ``+`` or ``!`` becomes empty, which never parses.
    """
    try:
        return settings_in(path.read_bytes())
    except (OSError, UnicodeError):
        return {}


def settings_in(data: bytes) -> dict[str, str]:
    """Do the same for the bytes of a file; raise UnicodeError if they are no text."""
    values: dict[str, str] = {}
    for _, name, value in _entries(_decode(data)[2].splitlines()):
        plain = name.lstrip(_OPERATORS)
        values[plain] = value if plain == name else ""
    return values


def _decode(data: bytes) -> tuple[bytes, str, str]:
    """Return the byte order mark, the encoding and the text."""
    for mark, encoding in _ENCODINGS:
        if data.startswith(mark):
            return mark, encoding, data[len(mark) :].decode(encoding)
    return b"", "utf-8", data.decode("utf-8")


def _entries(lines: list[str]) -> list[tuple[int, str, str]]:
    """Return the line number, lowercase key and value of each entry of the section."""
    found = []
    inside = False
    for number, line in enumerate(map(str.strip, lines)):
        if line.startswith("["):
            inside = line.lower().startswith(_SECTION)  # a comment may follow
        elif inside and "=" in line:
            key, _, value = line.partition("=")
            found.append((number, key.strip().lower(), value))
    return found


def with_settings(data: bytes, values: Mapping[str, str]) -> bytes:
    """Return the bytes of the file with these values, and leave every other byte alone."""
    mark, encoding, text = _decode(data)
    lines = text.splitlines(keepends=True)
    end = "\r\n" if "\r\n" in text else "\n"
    entries = _entries(lines)
    added = []
    for key, value in values.items():
        places = [
            (number, name) for number, name, _ in entries if name.lstrip(_OPERATORS) == key.lower()
        ]
        if not places:
            added.append(f"{key}={value}{end}")
        elif len(places) > 1 or places[0][1] != key.lower():
            raise ValueError(f"{key} is written more than once or with an operator")
        else:
            number = places[0][0]
            line = lines[number]
            ending = line[len(line.rstrip("\r\n")) :]
            lines[number] = f"{line.partition('=')[0]}={value}{ending}"
    if added:
        headers = [n for n, line in enumerate(lines) if line.strip().lower().startswith(_SECTION)]
        if not headers:
            if lines and not lines[-1].endswith(("\r", "\n")):
                lines[-1] += end
            lines += [end] if lines else []
            headers = [len(lines)]
            lines.append(SECTION + end)
        elif not lines[headers[0]].endswith(("\r", "\n")):
            lines[headers[0]] += end
        lines[headers[0] + 1 : headers[0] + 1] = added
    return mark + "".join(lines).encode(encoding)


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


def _wanted(paths: list[str], known: Collection[str], last: str | None) -> list[str]:
    """Return a list without the known pipelines, or with one of them at its end."""
    if last is not None and paths and paths[-1] in known:
        return paths
    return [path for path in paths if path not in known] + ([] if last is None else [last])


def change_pipelines(text: str, known: Collection[str], last: str | None) -> tuple[str, int]:
    """Make ``last`` the last pipeline of every list, or remove the known ones without it.

    Return the new text and the number of changed lists. Everything else in the text stays, and
    the result is read again: ValueError means that this would not have worked.
    """
    before = pipeline_stacks(text)
    # Each open parenthesis: its key, whether it is in the stacks, its start, its texts and paths.
    nested: list[tuple[str, bool, int, list[str], list[str]]] = [("", False, 0, [], [])]
    edits: list[tuple[int, int, str]] = []
    previous: list[str] = ["", ""]
    for match in _TOKEN.finditer(text.rstrip()):
        mark, quoted, bare = match.groups()
        if mark == "(":
            key = previous[0].lower() if previous[1] == "=" else ""
            inside = nested[-1][1] or key == "pipelinestacks"
            nested.append((key, inside, match.end(), [], []))
        elif mark == ")":
            key, inside, start, raw, paths = nested.pop()
            wanted = _wanted(paths, known, last)
            if key == "pipelines" and inside and wanted != paths:
                kept = [each for each, path in zip(raw, paths, strict=True) if path not in known]
                kept += [] if last is None else [f'"{last}"']
                edits.append((start, match.start(1), ",".join(kept)))
        elif mark is None:
            nested[-1][3].append(match[0].strip())
            nested[-1][4].append(bare if quoted is None else quoted)
        previous = [previous[1], mark or (bare if quoted is None else quoted)]
    for start, stop, content in reversed(edits):
        text = text[:start] + content + text[stop:]
    expected = [(name, [_wanted(each, known, last) for each in lists]) for name, lists in before]
    if pipeline_stacks(text) != expected:
        raise ValueError("a stack has no list of pipelines")
    return text, len(edits)
