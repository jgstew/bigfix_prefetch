#!/usr/bin/env python
"""Find the real prefetch lines in ActionScript text (#27).

find_prefetches() returns each line that is a prefetch statement or a prefetch
block item, and skips:

- `//` comment lines;
- the body of `createfile until <MARKER>`, up to the first line that equals
  the marker once stripped, since that body is file content, not ActionScript;
- lines that only mention the word, and `begin prefetch block` and
  `end prefetch block`.

Commands match in any case after leading whitespace, as a BigFix 11.0.7.61
client accepts them (fixtures 134, 139, 169-172). A line with a {relevance
substitution} is returned with kind "dynamic": it is a real prefetch, but its
size and hashes are only known when the client evaluates it.

rewrite_prefetches() applies a fix to the lines found, by line number, so the
same text in a comment or a createfile body is never touched.
"""

from __future__ import absolute_import

import re

from .prefetch_parse import BLOCK_PREFIX_RE, NOHASH_PREFIX_RE

NEWLINE_RE = re.compile(r"(\r\n|\r|\n)")
STATEMENT_RE = re.compile(r"\s*prefetch\s+\S", re.IGNORECASE)
CREATEFILE_RE = re.compile(r"\s*createfile\s+until\s+(\S+)", re.IGNORECASE)
COMMENT_RE = re.compile(r"\s*//")

KINDS = ("statement", "block", "nohash", "dynamic")
STATEMENT_KINDS = ("statement",)


def _split(text):
    """(lines, line endings): the line endings list is one shorter, or the same
    length when the text ends with one"""
    parts = NEWLINE_RE.split(text)
    return parts[0::2], parts[1::2]


def _kind(line):
    """the kind of prefetch a line is, or None"""
    if NOHASH_PREFIX_RE.match(line):
        return "nohash"
    if BLOCK_PREFIX_RE.match(line):
        kind = "block"
    elif STATEMENT_RE.match(line):
        kind = "statement"
    else:
        return None
    return "dynamic" if "{" in line else kind


def find_prefetches(actionscript):
    """[(line number, line, kind)] for each prefetch line in the text.

    Line numbers start at 1 and count LF, CRLF and lone CR line endings. The
    line is returned as written, without its line ending. kind is
    "statement", "block" (an `add prefetch item`), "nohash" (an `add nohash
    prefetch item`) or "dynamic" (a statement or block item with a {relevance
    substitution}).
    """
    found = []
    marker = None
    for number, line in enumerate(_split(actionscript)[0], 1):
        if marker is not None:
            # inside a createfile body, up to and including its marker line
            marker = None if line.strip() == marker else marker
            continue
        if COMMENT_RE.match(line):
            continue
        createfile = CREATEFILE_RE.match(line)
        if createfile:
            marker = createfile.group(1)
            continue
        kind = _kind(line)
        if kind:
            found.append((number, line, kind))
    return found


def mixes_statements_and_block(found):
    """True if find_prefetches() results have both prefetch statements and
    prefetch block items. In one action the client rejects that with
    "Command invalid outside prefetch block" (fixture 151), so pass one
    action's ActionScript at a time."""
    spellings = set()
    for _, line, kind in found:
        if kind == "dynamic":
            kind = "block" if BLOCK_PREFIX_RE.match(line) else "statement"
        spellings.add("statement" if kind in STATEMENT_KINDS else "block")
    return len(spellings) == 2


def rewrite_prefetches(actionscript, fix, kinds=("statement", "block")):
    """The text with fix() applied to each prefetch line of the given kinds.

    fix gets the line without its leading whitespace and returns the new line,
    or None to keep it. The leading whitespace, the other lines and every line
    ending are kept as written. An exception from fix is not caught.
    """
    lines, endings = _split(actionscript)
    for number, line, kind in find_prefetches(actionscript):
        if kind not in kinds:
            continue
        body = line.lstrip()
        fixed = fix(body)
        if fixed is not None:
            lines[number - 1] = line[: len(line) - len(body)] + fixed
    endings.append("")
    return "".join(line + ending for line, ending in zip(lines, endings))


def main():
    """Only called if this script is run directly"""
    sample = (
        "// prefetch a.exe sha1:0 size:1 http://e.com/a.exe\n"
        "prefetch b.exe sha1:0 size:1 http://e.com/b.exe\n"
        "createfile until END\n"
        "prefetch c.exe sha1:0 size:1 http://e.com/c.exe\n"
        "END\n"
    )
    for number, line, kind in find_prefetches(sample):
        print(number, kind, line)


# if called directly, then run this example:
if __name__ == "__main__":
    main()
