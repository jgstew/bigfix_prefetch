"""tests for hash fields with a malformed value

A hash field that is present but malformed is read as written, so
check_prefetch() reports it with its format code (`sha1-bad-length`,
`sha256-not-hex`, ...) instead of treating the hash as missing. Before, a
block item read `sha1=!x` as no sha1 at all and passed on its sha256, and a
statement raised on it (`unparsable`); the review of PR #37 found that the
two spellings disagreed.
"""

# pylint: disable=line-too-long

import warnings

import pytest

from bigfix_prefetch.prefetch_parse import parse_prefetch
from bigfix_prefetch.prefetch_validate import check_prefetch

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
URL = "https://e.com/a.exe"


def _line(prefetch_type, sha1, sha256=SHA256):
    """a statement or block item with the given hash values"""
    if prefetch_type == "statement":
        return "prefetch a.exe sha1:%s size:5 %s sha256:%s" % (sha1, URL, sha256)
    return "add prefetch item name=a.exe sha1=%s size=5 url=%s sha256=%s" % (
        sha1,
        URL,
        sha256,
    )


def _errors(line):
    """error codes check_prefetch() gives a line"""
    return [
        p["code"] for p in check_prefetch(line)["problems"] if p["severity"] == "error"
    ]


@pytest.mark.parametrize("prefetch_type", ["statement", "block"])
@pytest.mark.parametrize(
    "value, code",
    [
        ("!x", "sha1-bad-length"),
        (SHA1[:-1] + "!", "sha1-not-hex"),
        ("g" * 40, "sha1-not-hex"),
        (SHA1 + "!", "sha1-bad-length"),
    ],
)
def test_malformed_sha1_gets_its_format_code(prefetch_type, value, code):
    """a malformed sha1 is an error with its format code, in both spellings"""
    line = _line(prefetch_type, value)
    assert _errors(line) == [code]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert parse_prefetch(line)["file_sha1"] == value


@pytest.mark.parametrize("prefetch_type", ["statement", "block"])
def test_malformed_sha256_gets_its_format_code(prefetch_type):
    """a sha256 with a stray character is read whole, not cut short"""
    line = _line(prefetch_type, SHA1, "!" + SHA256)
    assert _errors(line) == ["sha256-bad-length"]


def test_empty_block_hash_value_is_an_error():
    """`sha1=` with no value is a malformed sha1, not a missing one"""
    line = _line("block", "")
    assert _errors(line) == ["sha1-bad-length"]


@pytest.mark.parametrize("prefetch_type", ["statement", "block"])
def test_good_hashes_unchanged(prefetch_type):
    """well-formed hashes read as before"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed = parse_prefetch(_line(prefetch_type, SHA1))
    assert parsed["file_sha1"] == SHA1 and parsed["file_sha256"] == SHA256
    assert not _errors(_line(prefetch_type, SHA1))


@pytest.mark.parametrize("prefetch_type", ["statement", "block"])
def test_relevance_in_a_hash_is_not_checked(prefetch_type):
    """a dynamic hash value like {parameter "h"} is not a format error"""
    line = _line(prefetch_type, '{parameter "h"}')
    assert not _errors(line)
