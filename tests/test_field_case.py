"""tests for field-name case and trailing comments (#35)

The convention is lowercase field names. A BigFix 11.0.7.61 client accepts
other cases for every field except a statement's `size:` (fixtures 158-168,
see #35), so a non-lowercase field name is a warning, and a non-lowercase
`size:` in a statement is an error. The parser reads field names in any case,
and ignores a trailing `// comment`, the same way stray_tokens() does.
"""

# pylint: disable=line-too-long

import warnings

import pytest

from bigfix_prefetch.prefetch_parse import parse_prefetch
from bigfix_prefetch.prefetch_validate import (
    PROBLEM_CODES,
    check_prefetch,
    validate_prefetch,
)
from bigfix_prefetch.prefetches_have_matching_hashes import (
    prefetches_have_matching_hashes,
)

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
SHA512 = "ab" * 64
OTHER_SHA512 = "cd" * 64
URL = "https://e.com/a.exe"

STATEMENT = "prefetch a.exe sha1:%s size:5 %s sha256:%s sha512:%s" % (
    SHA1,
    URL,
    SHA256,
    SHA512,
)
BLOCK = "add prefetch item name=a.exe sha1=%s size=5 url=%s sha256=%s sha512=%s" % (
    SHA1,
    URL,
    SHA256,
    SHA512,
)
EXPECTED = {
    "file_name": "a.exe",
    "file_size": "5",
    "file_sha1": SHA1,
    "file_sha256": SHA256,
    "file_sha512": SHA512,
    "download_url": URL,
}


def _parsed_fields(text):
    """the parsed fields of a line, without raw_prefetch"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed = parse_prefetch(text)
    parsed.pop("raw_prefetch")
    return parsed


def _case_problems(result):
    """the field-name-case problems in a check_prefetch result"""
    return [p for p in result["problems"] if p["code"] == "field-name-case"]


# --- parsing reads field names in any case ---


@pytest.mark.parametrize(
    "text",
    [
        STATEMENT.replace("sha1:", "SHA1:"),
        STATEMENT.replace("sha256:", "SHA256:"),
        STATEMENT.replace("sha512:", "SHA512:"),
        STATEMENT.replace("size:", "SIZE:"),
        # fixture 165: every statement field in mixed case
        STATEMENT.replace("sha1:", "sHa1:")
        .replace("size:", "SiZe:")
        .replace("sha256:", "ShA256:")
        .replace("sha512:", "sHa512:"),
    ],
)
def test_parse_statement_field_names_any_case(text):
    """a statement's fields are read whatever the case of their names"""
    assert _parsed_fields(text) == dict(EXPECTED, prefetch_type="statement")


@pytest.mark.parametrize(
    "text",
    [
        BLOCK.replace("name=", "NAME=")
        .replace("sha1=", "SHA1=")
        .replace("size=", "SIZE=")
        .replace("url=", "URL=")
        .replace("sha256=", "SHA256=")
        .replace("sha512=", "SHA512="),
        # fixture 166: every block item field in mixed case
        BLOCK.replace("name=", "NaMe=")
        .replace("sha1=", "sHa1=")
        .replace("size=", "SiZe=")
        .replace("url=", "UrL=")
        .replace("sha256=", "ShA256=")
        .replace("sha512=", "sHa512="),
    ],
)
def test_parse_block_field_names_any_case(text):
    """a block item's fields are read whatever the case of their names"""
    assert _parsed_fields(text) == dict(EXPECTED, prefetch_type="block")


def test_parse_lowercase_unchanged():
    """lowercase lines without comments parse exactly as before"""
    assert _parsed_fields(STATEMENT) == dict(EXPECTED, prefetch_type="statement")
    assert _parsed_fields(BLOCK) == dict(EXPECTED, prefetch_type="block")


# --- parsing ignores a trailing // comment ---


def test_parse_ignores_sha512_in_comment():
    """a sha512 only in a trailing comment is not read"""
    text = "prefetch a.exe sha1:%s size:5 %s sha256:%s // sha512:%s" % (
        SHA1,
        URL,
        SHA256,
        SHA512,
    )
    parsed = _parsed_fields(text)
    assert "file_sha512" not in parsed
    assert parsed["file_sha256"] == SHA256


def test_parse_ignores_sha256_in_comment():
    """a sha256 only in a trailing comment is not read, and is reported missing"""
    text = "prefetch a.exe sha1:%s size:5 %s // sha256:%s" % (SHA1, URL, SHA256)
    with pytest.warns(UserWarning, match="sha256 is missing"):
        parsed = parse_prefetch(text)
    assert "file_sha256" not in parsed
    assert parsed["raw_prefetch"] == text
    codes = [p["code"] for p in check_prefetch(text)["problems"]]
    assert "sha256-missing" in codes


def test_parse_ignores_comment_in_block():
    """a block item's trailing comment is not read either"""
    text = "add prefetch item name=a.exe sha1=%s size=5 url=%s //sha256=%s" % (
        SHA1,
        URL,
        SHA256,
    )
    assert "file_sha256" not in _parsed_fields(text)


def test_parse_comment_needs_whitespace_before_it():
    """`//` that does not follow whitespace, as in a URL, is not a comment"""
    text = "prefetch a.exe sha1:%s size:5 https://e.com//a.exe sha256:%s" % (
        SHA1,
        SHA256,
    )
    parsed = _parsed_fields(text)
    assert parsed["download_url"] == "https://e.com//a.exe"
    assert parsed["file_sha256"] == SHA256


def test_parse_comment_inside_relevance_is_kept():
    """` //` inside a {relevance} substitution does not start a comment"""
    text = 'prefetch {"a" & " //b"} sha1:%s size:5 %s sha256:%s' % (SHA1, URL, SHA256)
    assert _parsed_fields(text)["file_sha256"] == SHA256


# --- validation: field-name-case ---


def test_field_name_case_is_a_problem_code():
    """field-name-case is part of the problem code API, after the older codes"""
    assert PROBLEM_CODES[-1] == "field-name-case"


@pytest.mark.parametrize("prefetch", [STATEMENT, BLOCK])
def test_lowercase_has_no_case_problem(prefetch):
    """lowercase field names are the convention: no problem"""
    assert check_prefetch(prefetch) == {"valid": True, "problems": []}


@pytest.mark.parametrize(
    "old, new",
    [
        ("sha1:", "SHA1:"),
        ("sha256:", "SHA256:"),
        ("sha256:", "ShA256:"),
        ("sha512:", "SHA512:"),
    ],
)
def test_statement_hash_name_case_is_a_warning(old, new):
    """a statement accepts hash names in any case, but it breaks convention"""
    result = check_prefetch(STATEMENT.replace(old, new), strict=True)
    assert result["valid"] is True
    problems = _case_problems(result)
    assert len(problems) == 1
    assert problems[0]["severity"] == "warning"
    assert new in problems[0]["message"]
    assert result["problems"] == problems


@pytest.mark.parametrize("new", ["SIZE:", "SiZe:", "Size:"])
def test_statement_size_case_is_an_error(new):
    """a statement's size: must be lowercase: the client rejects the line"""
    result = check_prefetch(STATEMENT.replace("size:", new))
    assert result["valid"] is False
    problems = _case_problems(result)
    assert len(problems) == 1
    assert problems[0]["severity"] == "error"
    assert new in problems[0]["message"]
    assert result["problems"] == problems


def test_each_off_case_field_is_its_own_problem():
    """fixture 165: one problem per field, the size one an error"""
    text = (
        STATEMENT.replace("sha1:", "sHa1:")
        .replace("size:", "SiZe:")
        .replace("sha256:", "ShA256:")
        .replace("sha512:", "sHa512:")
    )
    result = check_prefetch(text)
    assert result["valid"] is False
    severities = [(p["message"].split()[-1], p["severity"]) for p in result["problems"]]
    assert severities == [
        ("sHa1:", "warning"),
        ("SiZe:", "error"),
        ("ShA256:", "warning"),
        ("sHa512:", "warning"),
    ]


@pytest.mark.parametrize("field", ["name", "sha1", "size", "url", "sha256", "sha512"])
def test_block_field_name_case_is_a_warning(field):
    """a block item accepts every field name in any case, size= included"""
    new = field.upper() + "="
    result = check_prefetch(BLOCK.replace(" %s=" % field, " " + new), strict=True)
    assert result["valid"] is True
    problems = _case_problems(result)
    assert len(problems) == 1
    assert problems[0]["severity"] == "warning"
    assert new in problems[0]["message"]
    assert result["problems"] == problems


def test_upper_case_hash_is_format_checked():
    """an uppercase hash field is read, so a bad value is caught (was ignored)"""
    text = STATEMENT.replace("sha512:" + SHA512, "SHA512:zz")
    codes = [p["code"] for p in check_prefetch(text)["problems"]]
    assert codes == ["sha512-bad-length", "field-name-case"]


def test_upper_case_sha256_is_not_missing():
    """an uppercase sha256 counts as a sha256"""
    text = "prefetch a.exe sha1:%s size:5 %s SHA256:%s" % (SHA1, URL, SHA256)
    codes = [p["code"] for p in check_prefetch(text, sha256_required=True)["problems"]]
    assert codes == ["field-name-case"]


def test_upper_case_sha512_counts_when_required():
    """an uppercase sha512 satisfies sha512_required"""
    text = STATEMENT.replace("sha512:", "SHA512:")
    assert check_prefetch(text, sha512_required=True)["valid"] is True


def test_case_ignores_comment_and_stray_text():
    """a comment or stray text is not a field, so its case is not checked"""
    text = STATEMENT + " // SIZE:5 SHA1:x"
    assert check_prefetch(text) == {"valid": True, "problems": []}


def test_case_ignores_repeated_field():
    """a repeated field is stray text; only the field read is case-checked"""
    text = STATEMENT + " SIZE:5"
    codes = [p["code"] for p in check_prefetch(text)["problems"]]
    assert codes == ["stray-text"]


def test_prefetch_command_case_is_not_a_field():
    """`Prefetch` and `ADD PREFETCH ITEM` are commands, not field names"""
    assert check_prefetch("P" + STATEMENT[1:])["valid"] is True
    assert _case_problems(check_prefetch("P" + STATEMENT[1:])) == []
    block = "ADD PREFETCH ITEM" + BLOCK[len("add prefetch item") :]
    assert _case_problems(check_prefetch(block)) == []


def test_dictionary_has_no_case_problem():
    """a dictionary has no field names to check"""
    assert check_prefetch(dict(EXPECTED))["valid"] is True


def test_validate_prefetch_warns_case_warning():
    """validate_prefetch() warns a case warning and stays True"""
    with pytest.warns(UserWarning, match="lowercase") as record:
        assert validate_prefetch(STATEMENT.replace("sha1:", "SHA1:")) is True
    assert len(record) == 1


def test_validate_prefetch_rejects_upper_size_statement():
    """validate_prefetch() is False for a statement with SIZE:"""
    with pytest.warns(UserWarning, match="lowercase"):
        assert validate_prefetch(STATEMENT.replace("size:", "SIZE:")) is False


# --- other functions see uppercase hashes now ---


def test_matching_hashes_compares_upper_case_sha512():
    """a wrong uppercase SHA512: no longer slips past the comparison"""
    one = STATEMENT.replace("sha512:", "SHA512:")
    two = STATEMENT.replace("sha512:" + SHA512, "sha512:" + OTHER_SHA512)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert prefetches_have_matching_hashes(one, two) is False
        assert prefetches_have_matching_hashes(one, STATEMENT) is True
