#!/usr/bin/env python
"""This script takes a bigfix prefetch and parses it into a hash dictionary

This is the opposite of:
- https://github.com/jgstew/generate_bes_from_template/blob/master/action_prefetch_from_template.py
"""

from __future__ import absolute_import

import re
import warnings

# a token is a run of non-space text; a {relevance substitution} counts as
# non-space text even with spaces inside it
TOKEN_RE = re.compile(r"(?:\{[^}]*\}|\S)+")
BLOCK_PREFIX_RE = re.compile(
    r"\s*add\s+(?:nohash\s+)?prefetch\s+item(?=\s|\Z)", re.IGNORECASE
)
NOHASH_PREFIX_RE = re.compile(
    r"\s*add\s+nohash\s+prefetch\s+item(?=\s|\Z)", re.IGNORECASE
)

# The fields each prefetch syntax defines, after `prefetch <name>` (a statement,
# which also has one URL token) or `add [nohash] prefetch item` (a block item).
# Field names match case-insensitively, though lowercase is the convention.
# This is the one list of allowed fields: the parser and stray_tokens() both
# build on it, and anything else that needs it should too.
PREFETCH_FIELDS = {
    "statement": ("sha1", "sha256", "sha512", "size"),
    "block": ("name", "sha1", "sha256", "sha512", "size", "url"),
}


def strip_comment(line):
    """the line up to a `//` comment that follows whitespace

    `//` inside a token, as in a URL, or inside a {relevance substitution},
    does not start a comment.
    """
    for token in TOKEN_RE.finditer(line):
        if token.group().startswith("//"):
            return line[: token.start()]
    return line


def line_tokens(line):
    """the tokens of a line, up to a `//` comment that follows whitespace"""
    return TOKEN_RE.findall(strip_comment(line))


def field_name(token, prefetch_type):
    """the field a token is in prefetch_type's syntax ("url" for a statement's
    URL), or None if it is not one"""
    names = "|".join(PREFETCH_FIELDS[prefetch_type])
    if prefetch_type == "block":
        match = re.match(r"(%s)=" % names, token, re.IGNORECASE)
    elif "://" in token:
        return "url"
    else:
        match = re.match(r"(%s):." % names, token, re.IGNORECASE)
    return match.group(1).lower() if match else None


def split_line(line):
    """(prefetch type, tokens after `prefetch <name>` or `add ... prefetch item`)

    A line is a block item if it starts with `add [nohash] prefetch item`, in
    any case, and a statement otherwise.
    """
    prefix = BLOCK_PREFIX_RE.match(line)
    if prefix:
        return "block", line_tokens(line[prefix.end() :])
    return "statement", line_tokens(line)[2:]


def sort_tokens(line):
    """Sort a line's tokens the way the client reads them.

    Returns (prefetch type, {field: token read}, [stray tokens],
    [(field, token) for every token that names a field]). When a field
    appears more than once, the client reads the last copy (fixtures 175-178
    on BigFix 11.0.7.61, see #35), so the earlier copies are stray. A
    statement's URL is the first token with `://`; any later one is stray.
    """
    prefetch_type, tokens = split_line(line)
    fields = [field_name(token, prefetch_type) for token in tokens]
    read_at = {}
    for index, field in enumerate(fields):
        if field is None or (
            field == "url" and prefetch_type == "statement" and field in read_at
        ):
            continue
        read_at[field] = index
    read = dict((field, tokens[index]) for field, index in read_at.items())
    kept = set(read_at.values())
    stray = [token for index, token in enumerate(tokens) if index not in kept]
    named = [(field, tokens[i]) for i, field in enumerate(fields) if field is not None]
    return prefetch_type, read, stray, named


def _value(read, field, pattern):
    """re.match of pattern on the value of the field read (after its `:` or
    `=`), or None if the line has no such field"""
    token = read.get(field)
    if token is None:
        return None
    return re.match(pattern, token[len(field) + 1 :])


def _required(match):
    """match.group(1), or AttributeError for a missing or malformed part, as
    parse_prefetch() has always raised (check_prefetch() reports it as
    unparsable)"""
    if match is None:
        raise AttributeError("'NoneType' object has no attribute 'group'")
    return match.group(1)


def _optional_hash(parsed_prefetch, read, field, missing_warning=None):
    """add file_<field> if the line has it, else warn missing_warning

    The value is read as written, even when malformed, so check_prefetch()
    reports it with its format code rather than as a missing hash.
    """
    match = _value(read, field, r"(.*)")
    if match:
        parsed_prefetch["file_" + field] = match.group(1)
    elif missing_warning:
        warnings.warn(missing_warning)


SHA1_MISSING = "prefetch is missing sha1 which is unusual, but valid"
SHA256_MISSING = "sha256 is missing which is valid unless enhanced security is enforced"


def parse_prefetch(prefetch):
    """parse bigfix prefetch

    The fields are read from the same tokens stray_tokens() sees: field names
    in any case (lowercase is the convention, see check_prefetch()), the last
    copy of a repeated field, and nothing after a trailing `// comment`. A
    line without a size field is not parsed into fields. sha1, sha256 and
    sha512 are each optional, with a warning for a missing sha1 or sha256;
    check_prefetch() decides whether the hashes a line has are enough. A line
    that is missing a required part, or has a malformed one, raises
    AttributeError.
    """
    parsed_prefetch = {}
    parsed_prefetch["raw_prefetch"] = prefetch
    prefetch_type, read, _, _ = sort_tokens(prefetch)
    if "size" not in read:
        return parsed_prefetch

    parsed_prefetch["prefetch_type"] = prefetch_type
    if prefetch_type == "statement":
        tokens = line_tokens(prefetch)
        command = re.match(r"prefetch\Z", tokens[0], re.IGNORECASE)
        parsed_prefetch["file_name"] = _required(
            command and re.match(r"(.+)", tokens[1])
        )
        parsed_prefetch["file_size"] = _required(_value(read, "size", r"(\d+)\Z"))
        # sha1 is optional (fixtures 132 and 136)
        _optional_hash(parsed_prefetch, read, "sha1", SHA1_MISSING)
        parsed_prefetch["download_url"] = _required(
            re.match(r"(.+)", read.get("url", ""))
        )
        # NOTE: sha256 is technically optional, though now "mandatory" for some configs
        _optional_hash(parsed_prefetch, read, "sha256", SHA256_MISSING)
        # optional, and accepted by 10.x and 11.0.7 clients; no warning if absent
        _optional_hash(parsed_prefetch, read, "sha512")
    else:
        parsed_prefetch["file_name"] = _required(_value(read, "name", r"(.+)"))
        parsed_prefetch["file_size"] = _required(_value(read, "size", r"(\d+)"))
        # NOTE: sha1 is NOT required, but always expected
        _optional_hash(parsed_prefetch, read, "sha1", SHA1_MISSING)
        parsed_prefetch["download_url"] = _required(_value(read, "url", r"(.*://.*)"))
        _optional_hash(parsed_prefetch, read, "sha256", SHA256_MISSING)
        _optional_hash(parsed_prefetch, read, "sha512")
    return parsed_prefetch


def main():
    """Only called if this script is run directly"""
    print(
        parse_prefetch(
            "add prefetch item name=LGPO.zip \
sha1=0c74dac83aed569607aaa6df152206c709eef769 size=815660 \
url=https://download.microsoft.com/download/8/5/C/85C25433-A1B0-4FFA-9429-7E023E7DA8D8/LGPO.zip \
sha256=6ffb6416366652993c992280e29faea3507b5b5aa661c33ba1af31f48acea9c4"
        )
    )
    print(
        parse_prefetch(
            "prefetch unzip.exe sha1:e1652b058195db3f5f754b7ab430652ae04a50b8 \
size:167936 http://software.bigfix.com/download/redist/unzip-5.52.exe"
        )
    )


# if called directly, then run this example:
if __name__ == "__main__":
    main()
