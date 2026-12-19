"""tests for check_prefetch's problem codes (#24), stray text (#25) and
file_name checks (#28) in prefetch_validate"""

# pylint: disable=line-too-long
# `== []` is meant: stray_tokens returns a list, never None
# pylint: disable=use-implicit-booleaness-not-comparison

import warnings

import pytest

from bigfix_prefetch import prefetch_validate
from bigfix_prefetch.prefetch_validate import (
    PREFETCH_FIELDS,
    check_prefetch,
    file_name_problem,
    stray_tokens,
    validate_prefetch,
)

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
URL = "https://e.com/a.exe"

STATEMENT = "prefetch a.exe sha1:%s size:5 %s sha256:%s" % (SHA1, URL, SHA256)
BLOCK = "add prefetch item name=a.exe sha1=%s size=5 url=%s sha256=%s" % (
    SHA1,
    URL,
    SHA256,
)
NOHASH = "add nohash prefetch item name=a.exe url=%s" % URL
DICT = {
    "file_name": "a.exe",
    "file_size": "5",
    "file_sha1": SHA1,
    "file_sha256": SHA256,
    "download_url": URL,
}


def _codes(result, severity=None):
    """the codes in a check_prefetch result, optionally of one severity"""
    return [
        problem["code"]
        for problem in result["problems"]
        if severity is None or problem["severity"] == severity
    ]


def _only(result, code):
    """the one problem with this code"""
    found = [problem for problem in result["problems"] if problem["code"] == code]
    assert len(found) == 1, result
    return found[0]


# --- #24: structured results ---


@pytest.mark.parametrize("prefetch", [STATEMENT, BLOCK, DICT])
def test_fully_valid_has_no_problems(prefetch):
    """a fully valid prefetch is valid and has no problems at all"""
    result = check_prefetch(prefetch)
    assert result == {"valid": True, "problems": []}


def test_problem_has_code_severity_and_message():
    """each problem is a dict of exactly code, severity and message"""
    result = check_prefetch("prefetch a.exe sha1:%s size:5 %s" % (SHA1, URL))
    assert result["valid"] is True
    for problem in result["problems"]:
        assert sorted(problem) == ["code", "message", "severity"]
        assert problem["severity"] in ("error", "info")
        assert problem["message"]


@pytest.mark.parametrize("empty", [None, "", {}, 0])
def test_code_empty(empty):
    """empty input: `empty`, error"""
    result = check_prefetch(empty)
    assert result["valid"] is False
    assert _only(result, "empty")["severity"] == "error"


@pytest.mark.parametrize(
    "line",
    [
        "prefetch a.exe size:10",
        "add prefetch item name=a.exe sha256=%s size=ABC url=%s" % (SHA256, URL),
    ],
)
def test_code_unparsable(line):
    """a line the parser cannot read: `unparsable`, error, and nothing else"""
    result = check_prefetch(line)
    assert result["valid"] is False
    assert _codes(result) == ["unparsable"]
    assert result["problems"][0]["severity"] == "error"


def test_unexpected_parser_error_is_raised(monkeypatch):
    """an AttributeError other than a failed regex match is not hidden"""

    def broken_parse(_text):
        raise AttributeError("something else")

    monkeypatch.setattr(prefetch_validate, "parse_prefetch", broken_parse)
    with pytest.raises(AttributeError, match="something else"):
        check_prefetch("prefetch a.exe size:10")


@pytest.mark.parametrize(
    "prefetch",
    [
        "prefetch a.exe sha1:%s %s sha256:%s" % (SHA1, URL, SHA256),
        dict((k, v) for k, v in DICT.items() if k != "file_size"),
    ],
)
def test_code_size_missing(prefetch):
    """no size: `size-missing`, error"""
    result = check_prefetch(prefetch)
    assert result["valid"] is False
    assert _only(result, "size-missing")["severity"] == "error"


@pytest.mark.parametrize("size", ["0", 0, -1, "ABC", "", "1.5", None])
def test_code_size_not_positive(size):
    """a size that is not a positive integer: `size-not-positive`, error"""
    result = check_prefetch(dict(DICT, file_size=size))
    assert result["valid"] is False
    assert _codes(result) == ["size-not-positive"]
    assert result["problems"][0]["severity"] == "error"


def test_code_size_not_positive_from_string():
    """size=0 in a line: `size-not-positive`"""
    result = check_prefetch(BLOCK.replace("size=5", "size=0"))
    assert _codes(result, "error") == ["size-not-positive"]


def test_code_sha1_missing_statement_is_info():
    """a statement without sha1 but with sha256: `sha1-missing`, info (#23)"""
    prefetch = dict(DICT, prefetch_type="statement")
    del prefetch["file_sha1"]
    result = check_prefetch(prefetch)
    assert result["valid"] is True
    assert _only(result, "sha1-missing")["severity"] == "info"


def test_code_sha1_missing_block_is_info_and_requires_sha256():
    """a block without sha1: `sha1-missing` info, and sha256 becomes required"""
    with_sha256 = "add prefetch item name=a.exe sha256=%s size=5 url=%s" % (SHA256, URL)
    result = check_prefetch(with_sha256)
    assert result["valid"] is True
    assert _codes(result) == ["sha1-missing"]
    assert result["problems"][0]["severity"] == "info"

    neither = "add prefetch item name=a.exe size=5 url=%s" % URL
    result = check_prefetch(neither)
    assert result["valid"] is False
    assert _only(result, "sha1-missing")["severity"] == "info"
    assert _only(result, "sha256-missing")["severity"] == "error"


@pytest.mark.parametrize(
    "prefetch",
    [
        "prefetch a.exe sha1:%s size:5 %s" % (SHA1, URL),
        "add prefetch item name=a.exe sha1=%s size=5 url=%s" % (SHA1, URL),
        dict((k, v) for k, v in DICT.items() if k != "file_sha256"),
    ],
)
def test_code_sha256_missing(prefetch):
    """no sha256: `sha256-missing`, info by default and error when required"""
    result = check_prefetch(prefetch)
    assert result["valid"] is True
    assert _codes(result) == ["sha256-missing"]
    assert result["problems"][0]["severity"] == "info"

    result = check_prefetch(prefetch, sha256_required=True)
    assert result["valid"] is False
    assert _codes(result) == ["sha256-missing"]
    assert result["problems"][0]["severity"] == "error"


@pytest.mark.parametrize(
    "hash_key,value,code",
    [
        ("file_sha1", SHA1[:-1], "sha1-bad-length"),
        ("file_sha1", SHA1 + "a", "sha1-bad-length"),
        ("file_sha1", "", "sha1-bad-length"),
        ("file_sha1", "z" * 40, "sha1-not-hex"),
        ("file_sha1", SHA1[:-1] + "\n", "sha1-not-hex"),
        ("file_sha1", 1234567890, "sha1-not-hex"),
        ("file_sha256", SHA256[:39], "sha256-bad-length"),
        ("file_sha256", SHA256 + "QQ", "sha256-bad-length"),
        ("file_sha256", "g" * 64, "sha256-not-hex"),
        ("file_sha256", None, "sha256-not-hex"),
    ],
)
def test_code_hash_format(hash_key, value, code):
    """a hash of the wrong length or not hexadecimal: its own code, error"""
    result = check_prefetch(dict(DICT, **{hash_key: value}))
    assert result["valid"] is False
    assert _codes(result) == [code]
    assert result["problems"][0]["severity"] == "error"


def test_hash_codes_from_string():
    """the hash codes come from lines too"""
    line = STATEMENT.replace(SHA1, "8d9b5190aace52a")
    assert _codes(check_prefetch(line)) == ["sha1-bad-length"]
    line = STATEMENT.replace(SHA256, "g" * 64)
    assert _codes(check_prefetch(line)) == ["sha256-not-hex"]


def test_both_bad_hashes_are_reported():
    """unlike validate_prefetch, check_prefetch reports every problem it finds"""
    result = check_prefetch(dict(DICT, file_sha1="z" * 40, file_size="0"))
    assert _codes(result) == ["sha1-not-hex", "size-not-positive"]


def test_code_nohash():
    """an `add nohash prefetch item`: `nohash` info, and size-missing error"""
    result = check_prefetch(NOHASH)
    assert result["valid"] is False
    assert _only(result, "nohash")["severity"] == "info"
    assert _only(result, "size-missing")["severity"] == "error"
    assert "nohash" not in _codes(check_prefetch(BLOCK))


def test_nohash_name_is_checked():
    """a nohash item's name is checked, though it has no size to parse"""
    assert "name-invalid" not in _codes(check_prefetch(NOHASH))
    bad = check_prefetch(NOHASH.replace("name=a.exe", "name=CON"))
    assert _only(bad, "name-invalid")["severity"] == "error"


def test_nohash_is_case_insensitive():
    """`ADD NoHash Prefetch Item` is a nohash item too"""
    assert "nohash" in _codes(check_prefetch("ADD NoHash Prefetch Item name=a.exe"))


@pytest.mark.parametrize(
    "line",
    [
        "prefetch a.exe sha1:%s size:5 %s" % (SHA1, URL),
        "add prefetch item name=a.exe size=5 url=%s" % URL,
    ],
)
def test_parse_warnings_reported_once(line):
    """check_prefetch emits no warnings; validate_prefetch says each reason once"""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = check_prefetch(line)
    assert not record
    assert len(_codes(result)) == len(set(_codes(result)))

    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        validate_prefetch(line)
    messages = [str(w.message) for w in record]
    # each reason once: exactly the validator's own messages, nothing repeated
    assert messages == [p["message"] for p in result["problems"]]


def test_check_does_not_change_dict_input():
    """check_prefetch leaves a dict input as it was"""
    prefetch = {
        "file_name": "a.exe",
        "file_size": "5",
        "file_sha1": SHA1,
        "download_url": URL,
    }
    before = dict(prefetch)
    check_prefetch(prefetch)
    assert prefetch == before


@pytest.mark.parametrize(
    "line",
    [
        STATEMENT,
        BLOCK,
        "prefetch a.exe sha1:%s size:5 %s" % (SHA1, URL),
        "add prefetch item name=a.exe sha256=%s size=5 url=%s" % (SHA256, URL),
        "add prefetch item name=a.exe size=5 url=%s" % URL,
        STATEMENT.replace("size:5", "size:0"),
        STATEMENT.replace(SHA1, "z" * 40),
    ],
)
def test_dict_input_same_as_string(line):
    """a parsed dict gives the same result as the line it came from"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed = prefetch_validate.parse_prefetch(line)
    from_dict = check_prefetch(parsed)
    from_line = check_prefetch(line)
    assert from_dict["valid"] is from_line["valid"]
    assert [(p["code"], p["severity"]) for p in from_dict["problems"]] == [
        (p["code"], p["severity"]) for p in from_line["problems"]
    ]


def test_validate_replays_up_to_first_error():
    """validate_prefetch warns check_prefetch's messages in order, up to the
    first error, as its early returns did"""
    prefetch = dict(DICT, file_sha1="z" * 40, file_size="0")
    result = check_prefetch(prefetch)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        assert validate_prefetch(prefetch) is False
    assert [str(w.message) for w in record] == [result["problems"][0]["message"]]


# --- #25: stray text ---

SHA256_INFO = (
    "INFO: sha256 is recommended, but missing. Please add it for future requirements."
)
SHA2_LINE = "prefetch a.exe sha1:%s size:5 %s sha2:%s" % (SHA1, URL, SHA256)
STRAY = [
    (
        "prefetch a.exe; filename*=UTF-8''a.exe sha1:%s size:5 %s sha256:%s"
        % (SHA1, URL, SHA256),
        ["filename*=UTF-8''a.exe"],
    ),
    (
        "prefetch a.exe sha1:%s size:5 https://e.com/My File.exe sha256:%s"
        % (SHA1, SHA256),
        ["File.exe"],
    ),
    (
        "add prefetch item name=a.exe sha1=%s size=5 url=https://e.com/My File.exe sha256=%s"
        % (SHA1, SHA256),
        ["File.exe"],
    ),
    (STATEMENT + " md5:abc", ["md5:abc"]),
    (SHA2_LINE, ["sha2:" + SHA256]),
]


@pytest.mark.parametrize("line,expected", STRAY)
def test_stray_tokens(line, expected):
    """stray_tokens lists the text the line's syntax does not define"""
    assert stray_tokens(line) == expected


@pytest.mark.parametrize(
    "line",
    [
        STATEMENT,
        BLOCK,
        NOHASH,
        STATEMENT + " // note",
        BLOCK + "\t// note with words",
        STATEMENT.upper().replace("PREFETCH A.EXE", "prefetch a.exe"),
        BLOCK.replace("name=", "NAME=").replace("url=", "Url="),
        "  " + STATEMENT,
        'prefetch {name of it} sha1:{x} size:{size of file "a b"} %s sha256:{y}' % URL,
    ],
)
def test_stray_tokens_clean(line):
    """clean lines, a spaced trailing comment, any case of the field names, and
    {relevance} substitutions with spaces in them have no stray text"""
    assert stray_tokens(line) == []


def test_comment_needs_whitespace_before():
    """`//` with no whitespace before it is not a comment"""
    assert stray_tokens(STATEMENT + " x// note") == ["x//", "note"]
    line = BLOCK.replace("add prefetch item", "add prefetch item// x")
    assert stray_tokens(line)[:2] == ["item//", "x"]


@pytest.mark.parametrize(
    "line,expected",
    [
        (STATEMENT + " " + URL, [URL]),
        (STATEMENT + " https://e.com/b.exe", ["https://e.com/b.exe"]),
        (STATEMENT + " SIZE:7", ["size:5"]),
        (BLOCK + " size=7", ["size=5"]),
        (BLOCK + " url=https://e.com/b.exe", ["url=" + URL]),
        (BLOCK + " Name=b.exe", ["name=a.exe"]),
    ],
)
def test_repeated_field_is_stray(line, expected):
    """a statement has one URL, and no field may appear twice: the client
    reads the last copy of a field (fixtures 175-178), so the earlier copies
    are the stray ones; a second URL in a statement is stray"""
    assert stray_tokens(line) == expected


def test_stray_tokens_not_a_string():
    """stray_tokens of a dict or None is empty"""
    assert stray_tokens(DICT) == []
    assert stray_tokens(None) == []


def test_fields_constant_drives_stray_tokens(monkeypatch):
    """PREFETCH_FIELDS is the one list of field names stray_tokens allows"""
    assert PREFETCH_FIELDS["statement"] == ("sha1", "sha256", "sha512", "size")
    assert PREFETCH_FIELDS["block"] == (
        "name",
        "sha1",
        "sha256",
        "sha512",
        "size",
        "url",
    )
    monkeypatch.setitem(PREFETCH_FIELDS, "statement", ("sha1", "sha256", "size", "md5"))
    assert stray_tokens(STATEMENT + " md5:abc") == []


@pytest.mark.parametrize("line,expected", STRAY)
def test_stray_text_is_info_by_default(line, expected):
    """by default stray text is an info problem and validate_prefetch ignores it"""
    result = check_prefetch(line)
    problem = _only(result, "stray-text")
    assert problem["severity"] == "info"
    assert all(token in problem["message"] for token in expected)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        lenient = validate_prefetch(line)
    assert lenient is True
    # the same warnings as before stray text was checked: only sha2's row
    # has no sha256
    expected = [SHA256_INFO] if line == SHA2_LINE else []
    assert [str(w.message) for w in record] == expected


@pytest.mark.parametrize("line,expected", STRAY)
def test_strict_rejects_stray_text(line, expected):
    """strict=True makes stray text an error that fails validate_prefetch"""
    result = check_prefetch(line, strict=True)
    assert result["valid"] is False
    assert _only(result, "stray-text")["severity"] == "error"
    with pytest.warns(UserWarning) as record:
        assert validate_prefetch(line, strict=True) is False
    messages = [str(w.message) for w in record]
    assert (
        "ERROR: prefetch has text its syntax does not define: " + ", ".join(expected)
        in messages
    )


@pytest.mark.parametrize("line", [STATEMENT, BLOCK, STATEMENT + " // note"])
def test_strict_passes_clean_lines(line):
    """strict=True accepts a clean line"""
    assert check_prefetch(line, strict=True) == {"valid": True, "problems": []}
    assert validate_prefetch(line, strict=True) is True


def test_strict_ignores_dicts():
    """a dict has no line, so no stray text"""
    assert check_prefetch(DICT, strict=True)["valid"] is True


# --- #28: file_name ---

BAD_NAMES = [
    "a<b>.exe",
    "a:b",
    "a/b",
    "a\\b",
    "a|b",
    "a?b",
    "a*b",
    'a"b',
    "a\tb",
    "a\x01b",
    "a\x7fb",
    "a b",
    "a b",
    "CON",
    "con.txt",
    "LPT1.log",
    "com9",
    "COM\u00b9",
    "lpt\u00b3.txt",
    "Nul.tar.gz",
    "name.",
    "name ",
    ".",
    "..",
    "",
    "a" * 256,
    "é" * 128,
    1234,
]
GOOD_NAMES = [
    "a.exe",
    "unzip.exe",
    "file.txt",
    "google.com",
    SHA1 + ".msi",
    "a.b.c.exe",
    "7z.dll.txt",
    "CONFIG.sys",
    "con-tool.exe",
    "COM10",
    "LPT0.log",
    "COM\u2074",
    "a.exe;",
    "été.txt",
    "a" * 255,
    '{parameter "name"}',
    "{x}<>?.exe",
]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_file_name_problem_rejects(name):
    """each non-portable name gets a reason"""
    reason = file_name_problem(name)
    assert isinstance(reason, str) and reason


@pytest.mark.parametrize("name", GOOD_NAMES)
def test_file_name_problem_accepts(name):
    """portable names, and names with {relevance}, have no problem"""
    assert file_name_problem(name) is None


@pytest.mark.parametrize("name", BAD_NAMES)
def test_dict_with_bad_name_fails(name):
    """validate_prefetch rejects a dict whose file_name is not portable"""
    result = check_prefetch(dict(DICT, file_name=name))
    assert _codes(result) == ["name-invalid"]
    assert result["problems"][0]["severity"] == "error"
    with pytest.warns(UserWarning, match="ERROR: prefetch file_name is not portable: "):
        assert validate_prefetch(dict(DICT, file_name=name)) is False


def test_dict_without_name_is_not_checked():
    """a dict with no file_name has no name problem"""
    prefetch = dict(DICT)
    del prefetch["file_name"]
    assert check_prefetch(prefetch)["valid"] is True


@pytest.mark.parametrize(
    "line",
    [
        "prefetch a<b>.exe sha1:%s size:5 %s" % (SHA1, URL),
        "add prefetch item name=CON sha1=%s size=5 url=%s" % (SHA1, URL),
        "prefetch my file.exe sha1:%s size:5 %s" % (SHA1, URL),
        "add prefetch item name=my file.exe sha1=%s size=5 url=%s" % (SHA1, URL),
    ],
)
def test_lines_with_bad_name_fail(line):
    """the issue #28 table: each line fails with name-invalid"""
    result = check_prefetch(line)
    assert _only(result, "name-invalid")["severity"] == "error"
    with pytest.warns(UserWarning, match="ERROR: prefetch file_name is not portable: "):
        assert validate_prefetch(line) is False


def test_name_split_by_space_is_named_in_full():
    """the name a space split is reported as written, not just its first part"""
    line = "prefetch my file.exe sha1:%s size:5 %s" % (SHA1, URL)
    assert "'my file.exe'" in _only(check_prefetch(line), "name-invalid")["message"]


@pytest.mark.parametrize("name", GOOD_NAMES + ["{name of it}"])
def test_lines_with_good_name_pass(name):
    """portable names in a line still validate"""
    line = "prefetch %s sha1:%s size:5 %s sha256:%s" % (name, SHA1, URL, SHA256)
    assert check_prefetch(line) == {"valid": True, "problems": []}


def test_block_with_name_last():
    """a block item may put name= last"""
    line = "add prefetch item sha1=%s size=5 url=%s sha256=%s name=a.exe" % (
        SHA1,
        URL,
        SHA256,
    )
    assert check_prefetch(line) == {"valid": True, "problems": []}
    assert _codes(check_prefetch(line[: -len("a.exe")] + "CON")) == ["name-invalid"]


def test_statement_must_start_with_prefetch():
    """a statement is read from `prefetch <name>` at the start of the line,
    the same tokens stray_tokens() sees; `prefetch` later in the line is not
    the command, so the line is unparsable"""
    line = "x prefetch a.exe sha1:%s size:5 %s sha256:%s" % (SHA1, URL, SHA256)
    assert _codes(check_prefetch(line)) == ["unparsable"]


def test_name_length_limit_is_in_utf8_bytes():
    """the limit is 255 bytes in UTF-8: 255 ASCII characters, fewer otherwise,
    and the message says so"""
    assert file_name_problem("a" * 255) is None
    assert file_name_problem("é" * 127) is None  # 254 bytes
    reason = file_name_problem("é" * 128)  # 128 characters, 256 bytes
    assert reason.endswith(
        "is longer than 255 bytes in UTF-8 (255 characters if all ASCII; "
        "non-ASCII characters take 2 to 4 bytes each)"
    )


# --- sha512 (#19) ---

SHA512 = "ab" * 64
STATEMENT_512 = STATEMENT + " sha512:" + SHA512
BLOCK_512 = BLOCK + " sha512=" + SHA512


@pytest.mark.parametrize(
    "prefetch", [STATEMENT_512, BLOCK_512, dict(DICT, file_sha512=SHA512)]
)
def test_sha512_is_valid_and_not_stray(prefetch):
    """a well-formed sha512 is valid, even with strict=True, and not stray text"""
    result = check_prefetch(prefetch, strict=True)
    assert result["valid"] is True
    assert result["problems"] == []
    assert stray_tokens(prefetch) == []


@pytest.mark.parametrize("prefetch", [STATEMENT, BLOCK, DICT])
def test_missing_sha512_is_not_reported_by_default(prefetch):
    """sha512 is optional: its absence is not a problem unless required"""
    assert "sha512-missing" not in _codes(check_prefetch(prefetch))


@pytest.mark.parametrize("prefetch", [STATEMENT, BLOCK, dict(DICT)])
def test_sha512_required(prefetch):
    """sha512_required=True makes a missing sha512 an error"""
    result = check_prefetch(prefetch, sha512_required=True)
    assert result["valid"] is False
    assert _only(result, "sha512-missing")["severity"] == "error"
    with pytest.warns(UserWarning, match="sha512 is missing but required"):
        assert validate_prefetch(prefetch, sha512_required=True) is False


@pytest.mark.parametrize("prefetch", [STATEMENT_512, BLOCK_512])
def test_sha512_required_and_present(prefetch):
    """with sha512 present, sha512_required=True passes"""
    assert check_prefetch(prefetch, sha512_required=True)["valid"] is True
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert validate_prefetch(prefetch, sha512_required=True) is True


@pytest.mark.parametrize(
    "value,code",
    [
        ("ab" * 63, "sha512-bad-length"),
        ("ab" * 65, "sha512-bad-length"),
        ("zz" * 64, "sha512-not-hex"),
        (12345, "sha512-not-hex"),
    ],
)
def test_sha512_format_codes(value, code):
    """a sha512 that is not 128 hex characters is an error with its own code"""
    result = check_prefetch(dict(DICT, file_sha512=value))
    assert result["valid"] is False
    assert _only(result, code)["severity"] == "error"


def test_sha512_format_in_a_line():
    """a short sha512 in a line is reported too"""
    result = check_prefetch(STATEMENT + " sha512:" + "ab" * 10)
    assert _codes(result, "error") == ["sha512-bad-length"]


def test_sha512_codes_are_listed():
    """the new codes are in PROBLEM_CODES, after the older ones"""
    codes = prefetch_validate.PROBLEM_CODES
    start = codes.index("sha512-missing")
    assert codes[start : start + 3] == (
        "sha512-missing",
        "sha512-bad-length",
        "sha512-not-hex",
    )
    assert codes.index("name-invalid") < start
    assert len(set(codes)) == len(codes)


def test_repeated_sha512_is_stray():
    """a repeated sha512 is stray, like any repeated field: the earlier copy"""
    assert stray_tokens(STATEMENT_512 + " sha512:" + "0" * 128) == ["sha512:" + SHA512]


def test_nohash_item_without_name_has_no_name_problem():
    """a nohash item with no name= has no name to check (fixture 152 ran)"""
    result = check_prefetch("add nohash prefetch item url=" + URL)
    assert "name-invalid" not in _codes(result)
    assert "nohash" in _codes(result)
