"""tests for prefetch_validate.validate_prefetch and is_hex_hash"""

# pylint: disable=line-too-long

import os
import warnings

import pytest

from bigfix_prefetch import prefetch_validate
from bigfix_prefetch.prefetch_validate import is_hex_hash, validate_prefetch

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
URL = "http://software.bigfix.com/download/redist/unzip-5.52.exe"

GOOD = [
    {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": SHA1,
        "file_sha256": SHA256,
        "download_url": URL,
    },
    "add prefetch item name=unzip.exe sha256=%s size=167936 url=%s" % (SHA256, URL),
    "add prefetch item name=unzip.exe sha1=%s size=167936 url=%s" % (SHA1, URL),
    "prefetch unzip.exe sha1:%s size:167936 %s" % (SHA1, URL),
    "prefetch file.txt sha1:4cbd040533a2f43fc6691d773d510cda70f4126a size:5 http://unknown sha256:41af286dc0b172ed2f1ca934fd2278de4a1192302ffa07087cea2682e7d372e3",
    "prefetch google.com sha1:f5c694d8dc2804e1fa61515a40b4088e5cd0b91c size:13794 http://google.com/google.com sha256:6378c533fa5224f21b177e72f172a949a5b16c6aad9be625435a0a797c0d31b0",
    # mixed-case hex is valid
    "prefetch a.exe sha1:%s size:10 https://x.com/a.exe sha256:%s"
    % (SHA1.upper(), SHA256[:32] + SHA256[32:].upper()),
]

BAD = {
    "size zero": "add prefetch item name=unzip.exe sha256=%s size=0 url=%s"
    % (SHA256, URL),
    "size not a number": "add prefetch item name=unzip.exe sha256=%s size=ABC url=%s"
    % (SHA256, URL),
    "size negative": "add prefetch item name=unzip.exe sha256=%s size=-1 url=%s"
    % (SHA256, URL),
    "block sha1 too short": "add prefetch item name=unzip.exe sha1=8d9b5190aace52a size=55 url=%s"
    % URL,
    "block sha256 too short": "add prefetch item name=unzip.exe sha256=%s size=55 url=%s"
    % (SHA256[:39], URL),
    "block sha1 too short with good sha256": "add prefetch item name=unzip.exe sha1=4cbd040533a2f43f sha256=%s size=55 url=%s"
    % (SHA256, URL),
    "dict sha256 too long": {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": SHA1,
        "file_sha256": SHA256 + "QQ",
        "download_url": URL,
    },
    # issue #18: right length but not hexadecimal
    "statement sha1 not hex": "prefetch a.exe sha1:%s size:10 https://x.com/a.exe sha256:%s"
    % ("z" * 40, SHA256),
    "statement sha256 not hex": "prefetch a.exe sha1:%s size:10 https://x.com/a.exe sha256:%s"
    % (SHA1, "g" * 64),
    "block sha1 not hex": "add prefetch item name=a.exe sha1=%s size=10 url=https://x.com/a.exe sha256=%s"
    % ("z" * 40, SHA256),
    "block sha256 not hex": "add prefetch item name=a.exe sha256=%s size=10 url=https://x.com/a"
    % ("g" * 64),
    "dict sha1 underscores": {
        "file_name": "a.exe",
        "file_size": "10",
        "file_sha1": "_" * 40,
        "file_sha256": SHA256,
        "download_url": "https://x.com/a.exe",
    },
    "dict sha256 one bad char": {
        "file_name": "a.exe",
        "file_size": "10",
        "file_sha1": SHA1,
        "file_sha256": SHA256[:-1] + "x",
        "download_url": "https://x.com/a.exe",
    },
    "dict sha1 trailing newline": {
        "file_name": "a.exe",
        "file_size": "10",
        "file_sha1": SHA1[:-1] + "\n",
        "download_url": "https://x.com/a.exe",
    },
    "dict sha1 not a string": {
        "file_name": "a.exe",
        "file_size": "10",
        "file_sha1": 1234567890,
        "download_url": "https://x.com/a.exe",
    },
}


@pytest.mark.parametrize("good", GOOD)
def test_valid_prefetches_pass(good):
    """every known-good prefetch form validates"""
    assert validate_prefetch(good) is True


@pytest.mark.parametrize("name", sorted(BAD))
def test_invalid_prefetches_fail(name):
    """each known-bad prefetch is rejected"""
    with pytest.warns(UserWarning):
        assert validate_prefetch(BAD[name]) is False


@pytest.mark.parametrize("empty", [None, "", {}, 0])
def test_empty_prefetch_fails(empty):
    """null, empty or falsey input is rejected with a warning"""
    with pytest.warns(UserWarning, match="empty or invalid"):
        assert validate_prefetch(empty) is False


def test_non_hex_warning_names_the_hash():
    """the warning for a bad hash says which hash and how long it must be"""
    with pytest.warns(UserWarning, match=r"sha1 must be exactly 40 hexadecimal"):
        validate_prefetch(BAD["statement sha1 not hex"])
    with pytest.warns(UserWarning, match=r"sha256 must be exactly 64 hexadecimal"):
        validate_prefetch(BAD["statement sha256 not hex"])


def test_unparseable_string_fails():
    """a string the parser cannot read is rejected, not raised"""
    with pytest.warns(UserWarning, match="could not be parsed"):
        assert validate_prefetch("prefetch a.exe size:10") is False


def test_unexpected_parser_error_is_raised(monkeypatch):
    """an AttributeError other than a failed regex match is not hidden"""

    def broken_parse(_text):
        raise AttributeError("something else")

    monkeypatch.setattr(prefetch_validate, "parse_prefetch", broken_parse)
    with pytest.raises(AttributeError, match="something else"):
        validate_prefetch("prefetch a.exe size:10")


def test_string_without_size_fails():
    """a string with no size: or size= is rejected"""
    with pytest.warns(UserWarning, match="size is missing"):
        assert validate_prefetch("prefetch a.exe sha1:%s %s" % (SHA1, URL)) is False


def test_dict_without_size_fails():
    """a dictionary with no file_size is rejected"""
    prefetch = {"file_name": "a.exe", "file_sha1": SHA1, "download_url": URL}
    with pytest.warns(UserWarning, match="size is missing"):
        assert validate_prefetch(prefetch) is False


@pytest.mark.parametrize("size", ["ABC", "", "1.5", None])
def test_dict_with_non_integer_size_fails(size):
    """a dictionary whose file_size is not an integer is rejected"""
    prefetch = dict(GOOD[0], file_size=size)
    with pytest.warns(UserWarning, match="size is invalid"):
        assert validate_prefetch(prefetch) is False


def test_dict_integer_size_accepted():
    """file_size may be an int as well as a string"""
    assert validate_prefetch(dict(GOOD[0], file_size=167936)) is True


def test_statement_dict_without_sha1_needs_another_hash():
    """a prefetch statement may omit sha1 when it has a sha256 (#23)"""
    prefetch = {
        "prefetch_type": "statement",
        "file_name": "a.exe",
        "file_size": "10",
        "file_sha256": SHA256,
        "download_url": URL,
    }
    with pytest.warns(UserWarning, match="sha1 is missing"):
        assert validate_prefetch(prefetch) is True
    del prefetch["file_sha256"]
    with pytest.warns(UserWarning, match="sha256 is missing but required"):
        assert validate_prefetch(prefetch) is False


def test_block_without_sha1_needs_sha256():
    """a block may omit sha1 only when sha256 is present"""
    with_sha256 = "add prefetch item name=a.exe sha256=%s size=10 url=%s" % (
        SHA256,
        URL,
    )
    assert validate_prefetch(with_sha256) is True
    neither = "add prefetch item name=a.exe size=10 url=%s" % URL
    with pytest.warns(UserWarning, match="sha256 is missing but required"):
        assert validate_prefetch(neither) is False


def test_sha256_required():
    """sha256_required=True rejects a prefetch without sha256"""
    statement = "prefetch unzip.exe sha1:%s size:167936 %s" % (SHA1, URL)
    assert validate_prefetch(statement) is True
    with pytest.warns(UserWarning, match="sha256 is missing but required"):
        assert validate_prefetch(statement, sha256_required=True) is False
    assert validate_prefetch(statement + " sha256:" + SHA256, True) is True


def test_dict_input_gets_raw_prefetch_note():
    """a dict input is given a raw_prefetch note for later warnings"""
    prefetch = dict(GOOD[0])
    validate_prefetch(prefetch)
    assert "raw_prefetch" in prefetch


@pytest.mark.parametrize(
    "value,length,expected",
    [
        ("a" * 40, 40, True),
        ("A" * 40, 40, True),
        ("0123456789abcdefABCDEF" + "0" * 18, 40, True),
        ("a" * 39, 40, False),
        ("a" * 41, 40, False),
        ("g" * 40, 40, False),
        ("a" * 39 + "\n", 40, False),
        ("a" * 40 + "\n", 40, False),
        (" " + "a" * 39, 40, False),
        ("", 40, False),
        (None, 40, False),
        (12345, 5, False),
        ("a" * 64, 64, True),
    ],
)
def test_is_hex_hash(value, length, expected):
    """is_hex_hash accepts only exactly `length` hex characters"""
    assert is_hex_hash(value, length) is expected


def test_main_prints_true(capsys):
    """running the module validates its example and prints True"""
    prefetch_validate.main()
    assert capsys.readouterr().out.strip() == "True"


def test_module_path(test_pip):
    """the module under test comes from ./src, or from the install with --test-pip"""
    src_dir = os.sep + "src" + os.sep
    in_src = src_dir in prefetch_validate.__file__
    assert in_src is not test_pip


# --- regression: validate_prefetch's result and warnings, pinned (issue #24) ---

SHA1_INFO = "Info: sha1 is missing, which is unusual"
SHA256_INFO = (
    "INFO: sha256 is recommended, but missing. Please add it for future requirements."
)


def _hash_error(name, length, value):
    return "ERROR: %s must be exactly %d hexadecimal characters: %r" % (
        name,
        length,
        value,
    )


def _unparsable(line):
    return (
        "ERROR: prefetch is invalid, could not be parsed\n"
        + line
        + "\n'NoneType' object has no attribute 'group'"
    )


NO_SHA256 = "prefetch unzip.exe sha1:%s size:167936 %s" % (SHA1, URL)
BLOCK_NO_SHA1 = "add prefetch item name=a.exe sha256=%s size=10 url=%s" % (SHA256, URL)
BLOCK_NO_HASHES = "add prefetch item name=a.exe size=10 url=%s" % URL
NOHASH = "add nohash prefetch item name=a.exe url=%s" % URL

# (input, validate_prefetch result, its warnings in order). These are the
# validator's own messages as master gave them before issue #24; master also
# passed on parse_prefetch()'s warnings, which only repeated them, and #24
# deliberately dropped those.
REGRESSION = [
    (GOOD[0], True, []),
    (GOOD[1], True, [SHA1_INFO]),
    (GOOD[2], True, [SHA256_INFO]),
    (GOOD[3], True, [SHA256_INFO]),
    (GOOD[4], True, []),
    (GOOD[5], True, []),
    (GOOD[6], True, []),
    (BAD["block sha1 not hex"], False, [_hash_error("sha1", 40, "z" * 40)]),
    (BAD["block sha1 too short"], False, [_hash_error("sha1", 40, "8d9b5190aace52a")]),
    (
        BAD["block sha1 too short with good sha256"],
        False,
        [_hash_error("sha1", 40, "4cbd040533a2f43f")],
    ),
    (BAD["block sha256 not hex"], False, [_hash_error("sha256", 64, "g" * 64)]),
    (BAD["block sha256 too short"], False, [_hash_error("sha256", 64, SHA256[:39])]),
    (BAD["dict sha1 not a string"], False, [_hash_error("sha1", 40, 1234567890)]),
    (
        BAD["dict sha1 trailing newline"],
        False,
        [_hash_error("sha1", 40, SHA1[:-1] + "\n")],
    ),
    (BAD["dict sha1 underscores"], False, [_hash_error("sha1", 40, "_" * 40)]),
    (
        BAD["dict sha256 one bad char"],
        False,
        [_hash_error("sha256", 64, SHA256[:-1] + "x")],
    ),
    (BAD["dict sha256 too long"], False, [_hash_error("sha256", 64, SHA256 + "QQ")]),
    (BAD["size negative"], False, [_unparsable(BAD["size negative"])]),
    (BAD["size not a number"], False, [_unparsable(BAD["size not a number"])]),
    (
        BAD["size zero"],
        False,
        ["ERROR: prefetch size is invalid\n" + str(BAD["size zero"])],
    ),
    (BAD["statement sha1 not hex"], False, [_hash_error("sha1", 40, "z" * 40)]),
    (BAD["statement sha256 not hex"], False, [_hash_error("sha256", 64, "g" * 64)]),
    (NO_SHA256, True, [SHA256_INFO]),
    (BLOCK_NO_SHA1, True, [SHA1_INFO]),
    (
        BLOCK_NO_HASHES,
        False,
        [
            SHA1_INFO,
            "ERROR: sha256 is missing but required, and there is no sha1 or "
            "sha512 to check the download\n" + BLOCK_NO_HASHES,
        ],
    ),
    (NOHASH, False, ["ERROR: prefetch size is missing\n" + NOHASH]),
    (None, False, ["ERROR: prefetch is empty or invalid"]),
    (
        {"file_name": "a.exe", "file_sha1": SHA1, "download_url": URL},
        False,
        [
            "ERROR: prefetch size is missing\n"
            "NOTE: source was a prefetch dictionary already"
        ],
    ),
]


@pytest.mark.parametrize("prefetch,expected,messages", REGRESSION)
def test_validate_result_and_warnings_unchanged(prefetch, expected, messages):
    """validate_prefetch gives today's result and warnings, in order, once each"""
    if isinstance(prefetch, dict):
        prefetch = dict(prefetch)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        assert validate_prefetch(prefetch) is expected
    assert [str(w.message) for w in record] == messages
