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


def strip_comment(line):
    """the line up to a `//` comment that follows whitespace

    `//` inside a token, as in a URL, or inside a {relevance substitution},
    does not start a comment.
    """
    for token in TOKEN_RE.finditer(line):
        if token.group().startswith("//"):
            return line[: token.start()]
    return line


def _search(pattern, text):
    """re.search, with field names matched in any case"""
    return re.search(pattern, text, re.IGNORECASE)


def parse_prefetch(prefetch):
    """parse bigfix prefetch using regex

    Field names match in any case, though lowercase is the convention (see
    check_prefetch()), and a trailing `// comment` is ignored.
    """
    parsed_prefetch = {}
    parsed_prefetch["raw_prefetch"] = prefetch
    line = strip_comment(prefetch)

    if _search(r"size:", line):
        parsed_prefetch["prefetch_type"] = "statement"
        parsed_prefetch["file_name"] = _search(r"prefetch (\S+) ", line).group(1)
        parsed_prefetch["file_size"] = _search(r" size:(\d+) ", line).group(1)
        parsed_prefetch["file_sha1"] = _search(r" sha1:(\w+) ", line).group(1)
        parsed_prefetch["download_url"] = _search(r" (\S+://\S+)", line).group(1)
        try:
            # NOTE: sha256 is technically optional, though now "mandatory" for some configs
            parsed_prefetch["file_sha256"] = _search(r" sha256:(\w+)", line).group(1)
        except AttributeError:
            warnings.warn(
                "sha256 is missing which is valid unless enhanced security is enforced"
            )
        sha512 = _search(r" sha512:(\w+)", line)
        if sha512:
            # optional, and accepted by 10.x and 11.0.7 clients; no warning if absent
            parsed_prefetch["file_sha512"] = sha512.group(1)
    if _search(r"size=", line):
        parsed_prefetch["prefetch_type"] = "block"
        parsed_prefetch["file_name"] = _search(r" name=(\S+)", line).group(1)
        parsed_prefetch["file_size"] = _search(r" size=(\d+)", line).group(1)
        try:
            # NOTE: sha1 is NOT required for prefetch blocks, but always expected
            parsed_prefetch["file_sha1"] = _search(r" sha1=(\w+)", line).group(1)
        except AttributeError:
            warnings.warn(
                "prefetch block is missing sha1 which is unusual, but technically valid"
            )
        parsed_prefetch["download_url"] = _search(r" url=(\S+://\S+)", line).group(1)
        try:
            # NOTE: sha256 is technically optional, though now "mandatory" for some configs
            parsed_prefetch["file_sha256"] = _search(r" sha256=(\w+)", line).group(1)
        except AttributeError:
            warnings.warn(
                "sha256 is missing which is valid unless enhanced security is enforced"
            )
        sha512 = _search(r" sha512=(\w+)", line)
        if sha512:
            parsed_prefetch["file_sha512"] = sha512.group(1)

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
