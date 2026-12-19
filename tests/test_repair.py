"""tests for repair_prefetch() (#26)

Two mistakes in a prefetch line can only mean one thing, so they are repaired
offline, with no download:

- a hash field name typo, keyed on the hash length: `sha2` or `sha25` with 64
  hex characters is sha256, and `sha5` or `sha51` with 128 is sha512. On a
  BigFix 11.0.7.61 client `sha2:` is a syntax error that fails the whole
  action (fixture 146);
- raw spaces in the URL, which become %20 (fixture 149 showed %20 works).

Nothing else changes, and a line with nothing to repair gives None.
"""

# pylint: disable=line-too-long

import pytest

from bigfix_prefetch import prefetch_repair
from bigfix_prefetch.prefetch_parse import parse_prefetch
from bigfix_prefetch.prefetch_repair import repair_prefetch

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
SHA512 = "ab" * 64
URL = "https://e.com/a.exe"

STATEMENT = "prefetch a.exe sha1:%s size:5 %s sha256:%s" % (SHA1, URL, SHA256)
BLOCK = "add prefetch item name=a.exe sha1=%s size=5 url=%s sha256=%s" % (
    SHA1,
    URL,
    SHA256,
)
GOOD_LINES = [
    STATEMENT,
    BLOCK,
    STATEMENT + " sha512:" + SHA512,
    BLOCK + " sha512=" + SHA512,
    "prefetch a.exe size:5 %s sha256:%s" % (URL, SHA256),
    "add nohash prefetch item name=a.exe url=" + URL,
    "add nohash prefetch item url=" + URL,
    "Prefetch a.exe SHA1:%s size:5 %s" % (SHA1, URL),
    STATEMENT + " // a note",
    "add prefetch item name={x} sha1={y} size={z} url={url}",
    "prefetch a.exe sha1:%s size:5 https://e.com/My%%20File.exe sha256:%s"
    % (SHA1, SHA256),
    "",
    "// prefetch a.exe sha2:" + SHA256,
    "begin prefetch block",
    "not a prefetch at all",
    "echo a https://e.com/My File.exe sha2:" + SHA256,
    "prefetch",
]


@pytest.mark.parametrize("line", GOOD_LINES)
def test_nothing_to_repair_gives_none(line):
    """a line with nothing to repair, valid or not, gives None"""
    assert repair_prefetch(line) is None


# ---- hash field name typos ----


@pytest.mark.parametrize("typo", ["sha2", "sha25", "SHA2", "Sha25"])
def test_sha256_typo_statement(typo):
    """sha2: and sha25: with 64 hex become sha256:"""
    line = "prefetch a.exe sha1:%s size:5 %s %s:%s" % (SHA1, URL, typo, SHA256)
    assert repair_prefetch(line) == STATEMENT


@pytest.mark.parametrize("typo", ["sha2", "sha25"])
def test_sha256_typo_block(typo):
    """sha2= and sha25= with 64 hex become sha256="""
    line = "add prefetch item name=a.exe sha1=%s size=5 url=%s %s=%s" % (
        SHA1,
        URL,
        typo,
        SHA256,
    )
    assert repair_prefetch(line) == BLOCK


@pytest.mark.parametrize("typo", ["sha5", "sha51", "SHA51"])
def test_sha512_typo(typo):
    """sha5: and sha51: with 128 hex become sha512:, in both spellings"""
    assert (
        repair_prefetch(STATEMENT + " %s:%s" % (typo, SHA512))
        == STATEMENT + " sha512:" + SHA512
    )
    assert (
        repair_prefetch(BLOCK + " %s=%s" % (typo, SHA512))
        == BLOCK + " sha512=" + SHA512
    )


@pytest.mark.parametrize(
    "line",
    [
        # separator that does not match the spelling
        "prefetch a.exe sha1:%s size:5 %s sha2=%s" % (SHA1, URL, SHA256),
        "add prefetch item name=a.exe sha1=%s size=5 url=%s sha2:%s"
        % (SHA1, URL, SHA256),
        # a length that does not fit the hash it would become
        "prefetch a.exe sha1:%s size:5 %s sha2:%s" % (SHA1, URL, SHA512),
        "prefetch a.exe sha1:%s size:5 %s sha5:%s" % (SHA1, URL, SHA256),
        "prefetch a.exe sha1:%s size:5 %s sha2:%s" % (SHA1, URL, SHA256[:-1]),
        "prefetch a.exe sha1:%s size:5 %s sha2:%sg" % (SHA1, URL, SHA256[:-1]),
        # no word boundary
        "prefetch a.exe sha1:%s size:5 %s xsha2:%s" % (SHA1, URL, SHA256),
        "prefetch a.exe sha1:%s size:5 %s sha2:%sx" % (SHA1, URL, SHA256),
        # other names that are not one of these typos
        "prefetch a.exe sha1:%s size:5 %s sha:%s" % (SHA1, URL, SHA256),
        "prefetch a.exe sha1:%s size:5 %s sha265:%s" % (SHA1, URL, SHA256),
    ],
)
def test_typo_left_alone(line):
    """only a typo with the right separator and exactly the right length"""
    assert repair_prefetch(line) is None


def test_typo_not_repaired_when_the_field_is_already_there():
    """a line that already has sha256 keeps its sha2 typo: repairing it would
    make a second sha256, and the client reads the last copy (#35)"""
    other = "1" * 64
    line = STATEMENT + " sha2:" + other
    assert repair_prefetch(line) is None


def test_typo_in_a_comment_is_left_alone():
    """a typo after `//` is part of the comment"""
    line = STATEMENT + " // was sha2:" + SHA256
    assert repair_prefetch(line) is None


def test_typo_repair_keeps_the_hash_case_and_gaps():
    """only the field name changes: the value and the whitespace stay"""
    upper = SHA256.upper()
    line = "prefetch a.exe\tsha1:%s  size:5 %s\tsha2:%s" % (SHA1, URL, upper)
    assert repair_prefetch(line) == "prefetch a.exe\tsha1:%s  size:5 %s\tsha256:%s" % (
        SHA1,
        URL,
        upper,
    )


# ---- spaces in the URL ----


def test_space_in_block_url():
    """url=https://e.com/My File.exe becomes My%20File.exe"""
    line = (
        "add prefetch item name=a.exe sha1=%s size=5 url=https://e.com/My File.exe sha256=%s"
        % (
            SHA1,
            SHA256,
        )
    )
    assert repair_prefetch(line) == (
        "add prefetch item name=a.exe sha1=%s size=5 url=https://e.com/My%%20File.exe sha256=%s"
        % (SHA1, SHA256)
    )


def test_space_in_statement_url():
    """the statement spelling works the same way"""
    line = "prefetch a.exe sha1:%s size:5 https://e.com/My File.exe sha256:%s" % (
        SHA1,
        SHA256,
    )
    repaired = repair_prefetch(line)
    assert repaired == (
        "prefetch a.exe sha1:%s size:5 https://e.com/My%%20File.exe sha256:%s"
        % (SHA1, SHA256)
    )
    assert parse_prefetch(repaired)["download_url"] == "https://e.com/My%20File.exe"


def test_two_spaces_give_two_escapes():
    """two separate spaces and a double space each give one %20 per space"""
    line = "prefetch a.exe sha1:%s size:5 https://e.com/My Big File.exe" % SHA1
    assert repair_prefetch(line).endswith("https://e.com/My%20Big%20File.exe")
    line = "prefetch a.exe sha1:%s size:5 https://e.com/My  File.exe" % SHA1
    assert repair_prefetch(line).endswith("https://e.com/My%20%20File.exe")


def test_url_at_the_end_of_the_line():
    """the join runs to the end of the line, and keeps a trailing comment"""
    line = (
        "add prefetch item name=a.exe sha1=%s size=5 url=https://e.com/My File.exe // note"
        % SHA1
    )
    assert repair_prefetch(line) == (
        "add prefetch item name=a.exe sha1=%s size=5 url=https://e.com/My%%20File.exe // note"
        % SHA1
    )


@pytest.mark.parametrize(
    "stop",
    ["sha256:" + SHA256, "SHA256:" + SHA256, "size:5", "foo:bar", "x=1"],
)
def test_join_stops_at_a_field(stop):
    """joining stops at a known field, in any case, or any field-shaped token"""
    line = "prefetch a.exe sha1:%s https://e.com/My File.exe %s" % (SHA1, stop)
    assert repair_prefetch(line) == (
        "prefetch a.exe sha1:%s https://e.com/My%%20File.exe %s" % (SHA1, stop)
    )


def test_block_join_stops_at_name_and_url():
    """a block item also stops at name= and url="""
    line = (
        "add prefetch item url=https://e.com/My File.exe name=a.exe size=5 sha256=%s"
        % SHA256
    )
    assert repair_prefetch(line) == (
        "add prefetch item url=https://e.com/My%%20File.exe name=a.exe size=5 sha256=%s"
        % SHA256
    )


@pytest.mark.parametrize(
    "line",
    [
        "prefetch a.exe sha1:%s size:5 https://e.com/My\tFile.exe" % SHA1,
        "prefetch a.exe sha1:%s size:5 https://e.com/My \tFile.exe" % SHA1,
        "prefetch a.exe sha1:%s size:5 https://e.com/My\xa0File.exe" % SHA1,
        "prefetch a.exe sha1:%s size:5 https://e.com/My\x0bFile.exe" % SHA1,
        "prefetch a.exe sha1:%s size:5 https://e.com/My\r\nFile.exe" % SHA1,
        "prefetch a.exe sha1:%s size:5 https://e.com/My \xa0File.exe" % SHA1,
        "add prefetch item name=a.exe size=5 url=https://e.com/My {x} sha256=%s"
        % SHA256,
        "add prefetch item name=a.exe size=5 url={x} File.exe sha256=%s" % SHA256,
    ],
)
def test_url_join_left_alone(line):
    """a tab, no-break space, vertical tab or line break in the gap, or a
    relevance substitution, means no change"""
    assert repair_prefetch(line) is None


def test_stray_text_by_the_name_is_left_alone():
    """stray text next to the name cannot be worked out, so it stays"""
    line = "prefetch a.exe; x sha1:%s size:5 %s sha256:%s" % (SHA1, URL, SHA256)
    assert repair_prefetch(line) is None


def test_statement_without_a_url_is_left_alone():
    """a statement with no `://` token has no URL to repair"""
    assert repair_prefetch("prefetch a.exe sha1:%s size:5 My File.exe" % SHA1) is None


# ---- both, idempotence, parsing ----


def test_both_repairs_in_one_line():
    """a typo and a URL space are both repaired"""
    line = (
        "prefetch a.exe sha1:%s size:5 https://e.com/My File.exe sha2:%s // keep  this"
        % (
            SHA1,
            SHA256,
        )
    )
    repaired = repair_prefetch(line)
    assert repaired == (
        "prefetch a.exe sha1:%s size:5 https://e.com/My%%20File.exe sha256:%s // keep  this"
        % (SHA1, SHA256)
    )
    parsed = parse_prefetch(repaired)
    assert parsed["file_sha256"] == SHA256
    assert parsed["download_url"] == "https://e.com/My%20File.exe"


@pytest.mark.parametrize(
    "line",
    [
        "prefetch a.exe sha1:%s size:5 https://e.com/My File.exe sha2:%s"
        % (SHA1, SHA256),
        "add prefetch item name=a.exe size=5 url=https://e.com/A B sha51=%s" % SHA512,
    ],
)
def test_idempotent(line):
    """repairing a repaired line changes nothing"""
    repaired = repair_prefetch(line)
    assert repaired is not None
    assert repair_prefetch(repaired) is None


def test_exported_from_the_package():
    """repair_prefetch is reachable as bigfix_prefetch.prefetch_repair"""
    # pylint: disable=import-outside-toplevel
    import bigfix_prefetch

    assert bigfix_prefetch.prefetch_repair is prefetch_repair


def test_main_prints_a_repair(capsys):
    """running the module prints an example repair"""
    prefetch_repair.main()
    assert "sha256" in capsys.readouterr().out


def test_every_valid_line_in_the_other_tests_is_left_alone():
    """no valid example line used elsewhere in the tests is changed"""
    # pylint: disable=import-outside-toplevel
    # pytest puts this folder on sys.path, so the other test modules import
    import test_check
    import test_field_case
    import test_parse_and_format
    import test_validate

    from bigfix_prefetch.prefetch_validate import check_prefetch

    lines = set()
    for module in (test_check, test_field_case, test_parse_and_format, test_validate):
        for value in vars(module).values():
            if isinstance(value, str) and "prefetch" in value:
                lines.add(value)
    valid = [line for line in lines if check_prefetch(line, strict=True)["valid"]]
    assert len(valid) > 5
    assert [line for line in valid if repair_prefetch(line) is not None] == []
