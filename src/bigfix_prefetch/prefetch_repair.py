#!/usr/bin/env python
"""Repair the prefetch mistakes that can only mean one thing (#26).

repair_prefetch() fixes two mistakes offline, with no download:

- a hash field name typo, keyed on the hash length: `sha2` or `sha25` with a
  64 hex character value is sha256, and `sha5` or `sha51` with a 128 hex
  character value is sha512. The separator must match the spelling (`:` in a
  statement, `=` in a block item), and the line must not already have the
  field, since a second copy would replace the first (the client reads the
  last copy of a field, see #35). On a BigFix 11.0.7.61 client `sha2:` is a
  syntax error that fails the whole action (fixture 146).
- raw spaces in the URL: the tokens after the URL, up to the next token that
  is a field or looks like one (`word:` or `word=`), are joined to it with
  %20 for each space. Any other whitespace in a gap (a tab, a no-break space,
  a line break), or a {relevance substitution}, means no change. Words after
  the URL that are not fields are taken to be part of it, as a raw space in a
  URL is the usual cause of them.

None means there was nothing this function can repair, not that the line is
valid: check it with check_prefetch(). For example, a second typo of a field
the first repair already supplied is left as it is.

Nothing else changes: the whitespace, the case of the values and a trailing
`// comment` are kept as written. Stray text next to the name can't be worked
out, so it stays for a person to fix.
"""

from __future__ import absolute_import

import re

from .prefetch_parse import BLOCK_PREFIX_RE, TOKEN_RE, field_name, strip_comment

# typo name -> (field, value length)
HASH_TYPOS = {
    "sha2": ("sha256", 64),
    "sha25": ("sha256", 64),
    "sha5": ("sha512", 128),
    "sha51": ("sha512", 128),
}
HASH_TYPO_RE = re.compile(r"(sha2|sha25|sha5|sha51)([:=])([0-9A-Fa-f]+)\Z", re.I)
FIELD_LIKE_RE = re.compile(r"\w+[:=]")


def _field_tokens(code):
    """(prefetch type, [match of each token after the command and name]), or
    (None, []) if the code is not a prefetch line"""
    prefix = BLOCK_PREFIX_RE.match(code)
    if prefix:
        return "block", list(TOKEN_RE.finditer(code, prefix.end()))
    tokens = list(TOKEN_RE.finditer(code))
    if len(tokens) < 2 or tokens[0].group().lower() != "prefetch":
        return None, []
    return "statement", tokens[2:]


def _typo_edits(prefetch_type, tokens):
    """(start, end, new text) for each hash field name typo to repair"""
    separator = "=" if prefetch_type == "block" else ":"
    present = {field_name(token.group(), prefetch_type) for token in tokens}
    edits = []
    for token in tokens:
        match = HASH_TYPO_RE.match(token.group())
        if not match or match.group(2) != separator:
            continue
        field, length = HASH_TYPOS[match.group(1).lower()]
        if len(match.group(3)) != length or field in present:
            continue
        edits.append((token.start(), token.start() + len(match.group(1)), field))
        present.add(field)
    return edits


def _url_edits(code, prefetch_type, tokens):
    """(start, end, new text) for raw spaces in the URL the client reads"""
    fields = [field_name(token.group(), prefetch_type) for token in tokens]
    if "url" not in fields:
        return []
    if prefetch_type == "statement":
        first = fields.index("url")  # a statement's first URL is read
    else:
        first = len(fields) - 1 - fields[::-1].index("url")  # the last url=
    last = first
    while (
        last + 1 < len(tokens)
        and fields[last + 1] is None
        and not FIELD_LIKE_RE.match(tokens[last + 1].group())
    ):
        last += 1
    if last == first:
        return []
    start, end = tokens[first].start(), tokens[last].end()
    text = code[start:end]
    gaps = [code[tokens[i].end() : tokens[i + 1].start()] for i in range(first, last)]
    # only plain spaces are joined: a tab, a no-break space or a line break in
    # a gap, or a {relevance substitution}, is left for a person
    if "{" in text or "}" in text or [gap for gap in gaps if gap.strip(" ")]:
        return []
    return [(start, end, text.replace(" ", "%20"))]


def repair_prefetch(prefetch):
    """The prefetch line with its one-meaning mistakes repaired, or None if
    there is nothing to repair. A pure string function: no network, no
    warnings. See the module docstring for the rules."""
    if not prefetch:
        return None
    code = strip_comment(prefetch)
    prefetch_type, tokens = _field_tokens(code)
    if prefetch_type is None:
        return None
    edits = _typo_edits(prefetch_type, tokens)
    edits.extend(_url_edits(code, prefetch_type, tokens))
    if not edits:
        return None
    # the typo and URL edits never overlap: a typo token is field-shaped, so
    # the URL join stops before it
    for start, end, text in sorted(edits, reverse=True):
        code = code[:start] + text + code[end:]
    return code + prefetch[len(strip_comment(prefetch)) :]


def main():
    """Only called if this script is run directly"""
    print(
        repair_prefetch(
            "prefetch unzip.exe sha1:e1652b058195db3f5f754b7ab430652ae04a50b8 "
            "size:167936 http://software.bigfix.com/download/redist/unzip-5.52.exe "
            "sha2:8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
        )
    )


# if called directly, then run this example:
if __name__ == "__main__":
    main()
