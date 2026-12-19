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
    stray_tokens,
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


def _case_problems(result, code="field-name-case"):
    """the field-name-case (or another code's) problems in a check_prefetch result"""
    return [p for p in result["problems"] if p["code"] == code]


def _codes(result):
    """the codes in a check_prefetch result, in order"""
    return [p["code"] for p in result["problems"]]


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


def test_case_codes_are_problem_codes():
    """field-name-case and command-case are part of the problem code API,
    after the older codes"""
    assert PROBLEM_CODES[-2:] == ("field-name-case", "command-case")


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


def test_case_ignores_comment():
    """a comment is not a field, so its case is not checked"""
    text = STATEMENT + " // SIZE:5 SHA1:x"
    assert check_prefetch(text) == {"valid": True, "problems": []}


def test_case_ignores_stray_text():
    """stray text that is not a field name is not case-checked"""
    for text in (STATEMENT + " Foo:1", STATEMENT + " SIZE", BLOCK + " Foo=1"):
        assert _codes(check_prefetch(text)) == ["stray-text"], text


def test_case_checks_every_copy_of_a_repeated_field():
    """a statement's SIZE: is an error even as the copy the client ignores"""
    result = check_prefetch(STATEMENT + " SIZE:5")
    assert _codes(result) == ["stray-text", "field-name-case"]
    assert result["valid"] is False
    result = check_prefetch(STATEMENT.replace("sha1:", "SHA1:x sha1:"))
    assert [p["severity"] for p in _case_problems(result)] == ["warning"]
    assert result["valid"] is True


# --- command case: the client accepts any case (fixtures 134, 139, 169-172) ---


@pytest.mark.parametrize(
    "text, written",
    [
        ("PREFETCH" + STATEMENT[len("prefetch") :], "PREFETCH"),
        ("pReFeTcH" + STATEMENT[len("prefetch") :], "pReFeTcH"),
        ("Prefetch" + STATEMENT[len("prefetch") :], "Prefetch"),
        ("ADD PREFETCH ITEM" + BLOCK[len("add prefetch item") :], "ADD PREFETCH ITEM"),
        ("Add Prefetch Item" + BLOCK[len("add prefetch item") :], "Add Prefetch Item"),
        (
            "ADD NOHASH PREFETCH ITEM name=a.exe url=" + URL,
            "ADD NOHASH PREFETCH ITEM",
        ),
    ],
)
def test_command_case_is_a_warning(text, written):
    """a command that is not lowercase is a warning, never a field problem"""
    result = check_prefetch(text)
    problems = _case_problems(result, "command-case")
    assert len(problems) == 1
    assert problems[0]["severity"] == "warning"
    assert problems[0]["message"].endswith(": " + written)
    assert _case_problems(result) == []


@pytest.mark.parametrize(
    "text", [STATEMENT, BLOCK, "add nohash prefetch item name=a.exe url=" + URL]
)
def test_lowercase_command_has_no_case_problem(text):
    """a lowercase command is the convention: no command-case problem"""
    assert _case_problems(check_prefetch(text), "command-case") == []


def test_upper_command_still_parses():
    """an uppercase command parses the same as lowercase"""
    assert _parsed_fields("PREFETCH" + STATEMENT[len("prefetch") :]) == dict(
        EXPECTED, prefetch_type="statement"
    )
    assert _parsed_fields(
        "ADD PREFETCH ITEM" + BLOCK[len("add prefetch item") :]
    ) == dict(EXPECTED, prefetch_type="block")


# --- size text inside a URL is part of the URL (fixtures 173, 174) ---


@pytest.mark.parametrize(
    "text, url",
    [
        (
            STATEMENT.replace(URL, URL + "?size=9999&FileSize=9999"),
            URL + "?size=9999&FileSize=9999",
        ),
        (
            STATEMENT.replace(URL, URL + "?a=size:9999&b=Size:9999"),
            URL + "?a=size:9999&b=Size:9999",
        ),
        (
            BLOCK.replace(URL, URL + "?a=size:9999&b=Size:9999"),
            URL + "?a=size:9999&b=Size:9999",
        ),
        (
            BLOCK.replace(URL, URL + "?size=9999&FileSize=9999"),
            URL + "?size=9999&FileSize=9999",
        ),
    ],
)
def test_size_text_in_url_is_part_of_the_url(text, url):
    """a URL whose query has size= or size: is read whole, and the line is valid"""
    parsed = _parsed_fields(text)
    assert parsed["download_url"] == url
    assert parsed["file_size"] == "5"
    assert check_prefetch(text, strict=True) == {"valid": True, "problems": []}


# --- a repeated field: the client reads the last copy (fixtures 175-178) ---


@pytest.mark.parametrize(
    "text, sep",
    [(STATEMENT, ":"), (BLOCK, "=")],
)
def test_repeated_field_reads_the_last_copy(text, sep):
    """sha256 twice: the parser reads the last copy, like the client, and the
    earlier copy is the stray one"""
    other = "0" * 64
    line = text.replace("sha256" + sep, "sha256%s%s sha256%s" % (sep, other, sep))
    assert _parsed_fields(line)["file_sha256"] == SHA256
    assert stray_tokens(line) == ["sha256%s%s" % (sep, other)]
    line = text.replace(
        "sha256%s%s" % (sep, SHA256),
        "sha256%s%s sha256%s%s" % (sep, SHA256, sep, other),
    )
    assert _parsed_fields(line)["file_sha256"] == other
    assert stray_tokens(line) == ["sha256%s%s" % (sep, SHA256)]


def test_parser_and_validator_read_the_same_token():
    """the token the parser reads is the one the validator case-checks as read"""
    line = STATEMENT.replace("sha1:", "Sha1:{x} sha1:")
    assert _parsed_fields(line)["file_sha1"] == SHA1
    assert stray_tokens(line) == ["Sha1:{x}"]
    line = STATEMENT.replace("size:5", "SIZE:x size:5")
    assert _parsed_fields(line)["file_size"] == "5"
    assert stray_tokens(line) == ["SIZE:x"]


def test_relevance_text_is_not_a_field():
    """field-like text inside a {relevance} URL is not read as a field"""
    url = 'https://e.com/{"a sha256:' + "0" * 64 + '"}'
    line = STATEMENT.replace(URL, url)
    parsed = _parsed_fields(line)
    assert parsed["download_url"] == url
    assert parsed["file_sha256"] == SHA256


def test_matching_hashes_uses_the_last_copy():
    """a wrong first copy that the client ignores does not fail the comparison"""
    line = STATEMENT.replace("sha256:", "sha256:%s sha256:" % ("0" * 64))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert prefetches_have_matching_hashes(line, STATEMENT) is True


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
