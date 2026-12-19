"""tests for prefetches with no sha1 (#23)

A BigFix 11.0.7.61 client accepts a prefetch statement with no sha1 when it
has a sha256 (fixture 132) or only a sha512 (fixture 136), and a block item
with no sha1 has always been valid. So sha1 is optional in both spellings: a
line without it parses, regenerates without a sha1 field, and validates, as
long as it has a sha256 or a sha512 to check the download against.
"""

# pylint: disable=line-too-long

import warnings

import pytest

from bigfix_prefetch.prefetch_from_dictionary import prefetch_from_dictionary
from bigfix_prefetch.prefetch_parse import parse_prefetch
from bigfix_prefetch.prefetch_validate import check_prefetch, validate_prefetch
from bigfix_prefetch.prefetches_have_matching_hashes import (
    prefetches_have_matching_hashes,
)

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
SHA512 = "ab" * 64
URL = "https://e.com/a.exe"

STATEMENT_SHA256 = "prefetch a.exe size:5 %s sha256:%s" % (URL, SHA256)
STATEMENT_SHA512 = "prefetch a.exe size:5 %s sha512:%s" % (URL, SHA512)
STATEMENT_BOTH = "prefetch a.exe size:5 %s sha256:%s sha512:%s" % (URL, SHA256, SHA512)
BLOCK_SHA256 = "add prefetch item name=a.exe size=5 url=%s sha256=%s" % (URL, SHA256)
BLOCK_SHA512 = "add prefetch item name=a.exe size=5 url=%s sha512=%s" % (URL, SHA512)
STATEMENT_NONE = "prefetch a.exe size:5 %s" % URL
BLOCK_NONE = "add prefetch item name=a.exe size=5 url=%s" % URL

NO_SHA1_LINES = [
    STATEMENT_SHA256,
    STATEMENT_SHA512,
    STATEMENT_BOTH,
    BLOCK_SHA256,
    BLOCK_SHA512,
]


def _parse(line):
    """parse_prefetch() and the messages it warned"""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        parsed = parse_prefetch(line)
    return parsed, [str(w.message) for w in caught]


def _codes(result, severity=None):
    """problem codes in a check_prefetch() result"""
    return [
        p["code"]
        for p in result["problems"]
        if severity is None or p["severity"] == severity
    ]


# ---- parse_prefetch() ----


def test_parse_statement_without_sha1():
    """a statement with no sha1 parses, with no file_sha1 key, and warns"""
    parsed, messages = _parse(STATEMENT_SHA256)
    assert parsed == {
        "raw_prefetch": STATEMENT_SHA256,
        "prefetch_type": "statement",
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha256": SHA256,
    }
    assert [m for m in messages if "sha1" in m] == [
        "prefetch is missing sha1 which is unusual, but valid"
    ]


def test_parse_statement_with_only_sha512():
    """a statement with only a sha512 parses (fixture 136)"""
    parsed, _ = _parse(STATEMENT_SHA512)
    assert "file_sha1" not in parsed and "file_sha256" not in parsed
    assert parsed["file_sha512"] == SHA512
    assert parsed["download_url"] == URL


def test_parse_block_without_sha1_warns_the_same_way():
    """a block item without sha1 warns with the same message as a statement"""
    _, messages = _parse(BLOCK_SHA256)
    assert "prefetch is missing sha1 which is unusual, but valid" in messages


@pytest.mark.parametrize(
    "line",
    [
        "prefetch a.exe sha1:%s size:5 %s sha256:%s" % (SHA1, URL, SHA256),
        "prefetch a.exe size:5 %s sha1:%s sha256:%s" % (URL, SHA1, SHA256),
    ],
)
def test_parse_statement_with_sha1_unchanged(line):
    """a statement with sha1, before or after the URL (fixture 133), still
    reads it and warns nothing about sha1"""
    parsed, messages = _parse(line)
    assert parsed["file_sha1"] == SHA1
    assert parsed["download_url"] == URL
    assert not [m for m in messages if "sha1" in m]


def test_parse_statement_with_a_malformed_sha1_is_an_error():
    """a sha1 that is there but malformed is read as written and is an error
    with its format code (see test_malformed_hash.py)"""
    line = "prefetch a.exe sha1:%s! size:5 %s sha256:%s" % (SHA1, URL, SHA256)
    assert _parse(line)[0]["file_sha1"] == SHA1 + "!"
    assert _codes(check_prefetch(line), "error") == ["sha1-bad-length"]


# ---- prefetch_from_dictionary() ----


@pytest.mark.parametrize(
    "prefetch_type, expected",
    [
        ("statement", STATEMENT_SHA256),
        (
            "block",
            "add prefetch item name=a.exe size=5 url=%s sha256=%s" % (URL, SHA256),
        ),
    ],
)
def test_format_without_sha1_leaves_the_field_out(prefetch_type, expected):
    """no file_sha1: no sha1 field at all, no KeyError and no `sha1:None`"""
    dictionary = {
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha256": SHA256,
    }
    assert prefetch_from_dictionary(dictionary, prefetch_type) == expected


def test_format_with_sha1_none_leaves_the_field_out():
    """file_sha1 set to None is treated as missing"""
    dictionary = {
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha1": None,
        "file_sha512": SHA512,
    }
    assert prefetch_from_dictionary(dictionary) == STATEMENT_SHA512


@pytest.mark.parametrize("line", NO_SHA1_LINES)
def test_round_trip_without_sha1(line):
    """parse → format → parse gives the same fields, and the same line"""
    first, _ = _parse(line)
    text = prefetch_from_dictionary(first)
    second, _ = _parse(text)
    assert text == line
    first.pop("raw_prefetch")
    second.pop("raw_prefetch")
    assert first == second


# ---- check_prefetch() / validate_prefetch() ----


@pytest.mark.parametrize("line", NO_SHA1_LINES)
def test_no_sha1_with_another_hash_is_valid(line):
    """no sha1 but a sha256 or sha512: valid, with `sha1-missing` as info"""
    result = check_prefetch(line)
    assert result["valid"] is True
    assert "sha1-missing" in _codes(result, "info")
    assert _codes(result, "error") == []
    assert validate_prefetch(line) is True


@pytest.mark.parametrize("line", [STATEMENT_NONE, BLOCK_NONE])
def test_no_hash_at_all_is_an_error(line):
    """no sha1, sha256 or sha512: the download cannot be checked, an error"""
    result = check_prefetch(line)
    assert result["valid"] is False
    assert _codes(result, "error") == ["sha256-missing"]


@pytest.mark.parametrize("line", [STATEMENT_SHA512, BLOCK_SHA512])
def test_sha256_required_still_applies_without_sha1(line):
    """sha256_required=True rejects a line with only a sha512"""
    result = check_prefetch(line, sha256_required=True)
    assert _codes(result, "error") == ["sha256-missing"]


def test_no_sha1_dictionary_statement_is_valid():
    """a dictionary statement with no sha1 but a sha256 is valid"""
    dictionary = {
        "prefetch_type": "statement",
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha256": SHA256,
    }
    assert check_prefetch(dictionary)["valid"] is True


# ---- prefetches_have_matching_hashes() ----


def test_matching_hashes_without_sha1():
    """two sha1-less lines with the same sha256 match"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert prefetches_have_matching_hashes(STATEMENT_SHA256, BLOCK_SHA256) is True
        assert prefetches_have_matching_hashes(STATEMENT_SHA512, BLOCK_SHA512) is True


@pytest.mark.parametrize("key", ["file_name", "file_size", "download_url"])
def test_format_still_needs_name_size_and_url(key):
    """a missing name, size or URL is still a KeyError, as before"""
    dictionary = {
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha1": SHA1,
    }
    del dictionary[key]
    with pytest.raises(KeyError):
        prefetch_from_dictionary(dictionary)


def test_format_constants_kept_for_callers():
    """the old format strings still give the same line as the function"""
    # pylint: disable=import-outside-toplevel
    from bigfix_prefetch.prefetch_from_dictionary import (
        FORMAT_PREFETCH_BLOCK_ITEM,
        FORMAT_PREFETCH_STATEMENT,
    )

    fields = {
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha1": SHA1,
    }
    assert FORMAT_PREFETCH_STATEMENT.format(**fields) == prefetch_from_dictionary(
        fields
    )
    assert FORMAT_PREFETCH_BLOCK_ITEM.format(**fields) == prefetch_from_dictionary(
        fields, "block"
    )


# ---- a misspelled sha1 is not a missing one (review of PR #37) ----


@pytest.mark.parametrize(
    "lookalike",
    [
        "sh1:" + SHA1,
        "sha:" + SHA1,
        "SHA1;" + SHA1,
        "sha1:",
        "sha1=" + SHA1,
        "hash:" + SHA1,
        SHA1,
    ],
)
def test_sha1_lookalike_in_a_statement_is_an_error(lookalike):
    """a stray token that looks like a sha1 makes `sha1-missing` an error"""
    line = "prefetch a.exe %s size:5 %s sha256:%s" % (lookalike, URL, SHA256)
    result = check_prefetch(line)
    assert result["valid"] is False
    # a word right after the name is also read as part of the name
    assert "sha1-missing" in _codes(result, "error")
    assert set(_codes(result, "error")) <= {"sha1-missing", "name-invalid"}
    assert lookalike in result["problems"][0]["message"]


def test_sha1_lookalike_in_a_block_item_is_an_error():
    """the same in a block item: `sha1:` is the statement spelling"""
    line = "add prefetch item name=a.exe sha1:%s size=5 url=%s sha256=%s" % (
        SHA1,
        URL,
        SHA256,
    )
    assert _codes(check_prefetch(line), "error") == ["sha1-missing"]


@pytest.mark.parametrize("stray", ["extra", "x:y", "md5:" + "a" * 32])
def test_other_stray_text_keeps_sha1_missing_info(stray):
    """stray text that does not look like a sha1 leaves it as info"""
    line = "prefetch a.exe size:5 %s sha256:%s %s" % (URL, SHA256, stray)
    result = check_prefetch(line)
    assert result["valid"] is True
    assert "sha1-missing" in _codes(result, "info")


def test_no_hash_message_names_every_hash():
    """the error for a line with no hash says sha1 and sha512 would do too"""
    message = check_prefetch(STATEMENT_NONE)["problems"][-1]["message"]
    assert "no sha1 or sha512 to check the download" in message


@pytest.mark.parametrize("key", ["file_sha1", "file_sha256", "file_sha512"])
def test_dictionary_hash_none_is_missing(key):
    """a hash set to None is missing in check_prefetch(), as in the formatter"""
    dictionary = {
        "file_name": "a.exe",
        "file_size": "5",
        "download_url": URL,
        "file_sha1": SHA1,
        "file_sha256": SHA256,
        "file_sha512": SHA512,
    }
    dictionary[key] = None
    result = check_prefetch(dictionary)
    assert result["valid"] is True
    assert not [code for code in _codes(result) if code.endswith("-not-hex")]
    assert dictionary[key] is None  # the input is not changed
