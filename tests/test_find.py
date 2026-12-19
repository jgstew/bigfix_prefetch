"""tests for find_prefetches() and rewrite_prefetches() (#27)

find_prefetches() finds the real prefetch lines in ActionScript text, unlike
the old example's `.*prefetch.*` regex: it skips `//` comments, lines that
only mention the word, and the body of `createfile until <MARKER>`. On a
BigFix 11.0.7.61 client the commands are case-insensitive (fixtures 134, 139,
169-172), and an action that mixes prefetch statements with a prefetch block
is a syntax error (fixture 151, "Command invalid outside prefetch block").
"""

# pylint: disable=line-too-long

import pytest

from bigfix_prefetch import prefetch_find
from bigfix_prefetch.prefetch_find import (
    find_prefetches,
    mixes_statements_and_block,
    rewrite_prefetches,
)

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
URL = "https://e.com/a.exe"
STATEMENT = "prefetch a.exe sha1:%s size:5 %s" % (SHA1, URL)
ITEM = "add prefetch item name=a.exe sha1=%s size=5 url=%s" % (SHA1, URL)
NOHASH = "add nohash prefetch item name=a.exe url=" + URL
DYNAMIC = "add prefetch item name=b.exe sha1={x} size={y} url={z}"

# like fixture 140: real lines next to lookalikes
SAMPLE = "\n".join(
    [
        "// " + STATEMENT,  # 1 comment
        STATEMENT,  # 2 statement
        "",  # 3
        "createfile until __EOF__",  # 4
        STATEMENT.replace("a.exe", "NotReal.txt"),  # 5 file content
        ITEM,  # 6 file content
        "__EOF__",  # 7
        'parameter "note" = "the prefetch step finished"',  # 8 mentions it
        "  " + STATEMENT.replace("a.exe", "c.exe"),  # 9 indented statement
    ]
)


def _kinds(text):
    """[(line number, kind)] of the prefetches found"""
    return [(number, kind) for number, _, kind in find_prefetches(text)]


def test_finds_only_real_lines():
    """comments, createfile bodies and mentions are skipped"""
    found = find_prefetches(SAMPLE)
    assert found == [
        (2, STATEMENT, "statement"),
        (9, "  " + STATEMENT.replace("a.exe", "c.exe"), "statement"),
    ]


def test_each_kind_of_block_line():
    """block items, nohash items and dynamic items each have a kind"""
    text = "\n".join(
        ["begin prefetch block", ITEM, NOHASH, DYNAMIC, "end prefetch block"]
    )
    assert _kinds(text) == [(2, "block"), (3, "nohash"), (4, "dynamic")]


def test_dynamic_statement():
    """a statement with a {relevance substitution} is dynamic"""
    assert _kinds("prefetch a.exe sha1:{x} size:{y} {z}") == [(1, "dynamic")]


def test_nohash_with_braces_stays_nohash():
    """a nohash item has no hash to fill in, so braces do not change its kind"""
    assert _kinds("add nohash prefetch item url={u}") == [(1, "nohash")]


@pytest.mark.parametrize(
    "line",
    [
        "PREFETCH a.exe sha1:%s size:5 %s" % (SHA1, URL),
        "Prefetch a.exe sha1:%s size:5 %s" % (SHA1, URL),
        "\tprefetch a.exe",
        "ADD PREFETCH ITEM name=a.exe",
        "Add  Nohash  Prefetch  Item url=" + URL,
    ],
)
def test_case_insensitive_after_leading_whitespace(line):
    """commands match in any case, after leading whitespace"""
    assert len(find_prefetches(line)) == 1


@pytest.mark.parametrize(
    "line",
    [
        "// prefetch a.exe",
        "   // add prefetch item name=a.exe",
        "prefetching a.exe",
        "prefetch",
        "add prefetch items name=a.exe",
        "begin prefetch block",
        "end prefetch block",
        "action uses wow64 redirection {not prefetch}",
        "echo prefetch a.exe",
        "",
        "   ",
    ],
)
def test_not_prefetch_lines(line):
    """a line that only contains the word, or a block's begin and end, is not
    returned"""
    assert not find_prefetches(line)


def test_after_createfile_body_lines_are_found_again():
    """a prefetch after the marker line is found"""
    text = "createfile until END\nprefetch x\nEND\n" + STATEMENT
    assert _kinds(text) == [(4, "statement")]


def test_createfile_marker_must_match_exactly():
    """only a line equal to the marker ends the body; a line that merely
    contains it does not"""
    text = "\n".join(
        ["createfile until END", "END OF FILE", "THE END", STATEMENT, "END", ITEM]
    )
    assert _kinds(text) == [(6, "block")]


def test_createfile_command_in_any_case():
    """`CreateFile Until` starts a body too"""
    text = "CreateFile Until __X__\n%s\n__X__\n%s" % (STATEMENT, STATEMENT)
    assert _kinds(text) == [(4, "statement")]


def test_unclosed_createfile_hides_the_rest():
    """with no marker line, the rest of the text is file content"""
    assert not find_prefetches("createfile until END\n" + STATEMENT)


def test_createfile_until_without_marker_is_ignored():
    """`createfile until` with no marker does not start a body"""
    assert _kinds("createfile until\n" + STATEMENT) == [(2, "statement")]


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_line_numbers_for_every_line_ending(newline):
    """line numbers are 1-based for LF, CRLF and lone CR, and the line comes
    back without its line ending"""
    text = newline.join(["x", STATEMENT, "y", ITEM, ""])
    assert find_prefetches(text) == [(2, STATEMENT, "statement"), (4, ITEM, "block")]


def test_mixed_line_endings():
    """a mix of line endings still counts each line once"""
    text = "a\r\nb\rc\n" + STATEMENT
    assert _kinds(text) == [(4, "statement")]


# ---- mixes_statements_and_block() ----


def test_mixes_statements_and_block():
    """statements and block items in one action: the client rejects it"""
    statement = find_prefetches(STATEMENT)
    block = find_prefetches("begin prefetch block\n%s\nend prefetch block" % ITEM)
    assert mixes_statements_and_block(statement + block) is True
    assert mixes_statements_and_block(statement) is False
    assert mixes_statements_and_block(block) is False
    assert mixes_statements_and_block([]) is False


def test_mix_counts_dynamic_by_its_spelling():
    """a dynamic statement mixed with a block item is a mix too"""
    found = find_prefetches("prefetch a {b}\n" + NOHASH)
    assert mixes_statements_and_block(found) is True
    found = find_prefetches("%s\n%s" % (DYNAMIC, NOHASH))
    assert mixes_statements_and_block(found) is False


# ---- rewrite_prefetches() ----


def _upper_url(line):
    """a fix that changes the line"""
    return line.replace(URL, URL.upper())


def test_rewrite_changes_only_real_lines():
    """the same text in a comment, a createfile body and a real line: only the
    real line changes"""
    text = "\r\n".join(
        [
            "// " + STATEMENT,
            "createfile until __EOF__",
            STATEMENT,
            "__EOF__",
            "  " + STATEMENT,
            "",
        ]
    )
    result = rewrite_prefetches(text, _upper_url)
    expected = "\r\n".join(
        [
            "// " + STATEMENT,
            "createfile until __EOF__",
            STATEMENT,
            "__EOF__",
            "  " + STATEMENT.replace(URL, URL.upper()),
            "",
        ]
    )
    assert result == expected


def test_rewrite_passes_the_line_without_indent_and_keeps_it():
    """the fix sees the line stripped; the indent and line ending are kept"""
    seen = []

    def fix(line):
        seen.append(line)
        return "X"

    assert rewrite_prefetches("\t" + STATEMENT + "\r\nz", fix) == "\tX\r\nz"
    assert seen == [STATEMENT]


def test_rewrite_keeps_a_line_when_the_fix_returns_none_or_raises():
    """None means no change; an exception from the fix is left to the caller"""
    assert rewrite_prefetches(STATEMENT, lambda line: None) == STATEMENT

    def broken(line):
        raise ValueError(line)

    with pytest.raises(ValueError):
        rewrite_prefetches(STATEMENT, broken)


def test_rewrite_only_the_kinds_asked_for():
    """by default only statements and block items are rewritten"""
    text = "\n".join([ITEM, NOHASH, DYNAMIC])
    assert rewrite_prefetches(text, lambda line: "X") == "\n".join(
        ["X", NOHASH, DYNAMIC]
    )
    assert rewrite_prefetches(text, lambda line: "X", kinds=("nohash",)) == "\n".join(
        [ITEM, "X", DYNAMIC]
    )


def test_rewrite_with_nothing_found():
    """text with no prefetch comes back unchanged"""
    assert rewrite_prefetches("a\r\nb", _upper_url) == "a\r\nb"


def test_main_prints_the_sample(capsys):
    """running the module prints what it finds"""
    prefetch_find.main()
    assert "statement" in capsys.readouterr().out


# ---- review of PR #39 ----


def test_brace_in_a_trailing_comment_is_not_dynamic():
    """a { after `//` is a comment, not a relevance substitution"""
    assert _kinds(STATEMENT + " // {note}") == [(1, "statement")]


def test_byte_order_mark_does_not_hide_the_first_line():
    """a BOM before line 1 is skipped when matching, and kept when rewriting"""
    text = "\ufeff" + STATEMENT + "\n\ufeff// " + STATEMENT
    assert _kinds(text) == [(1, "statement")]
    assert (
        rewrite_prefetches(text, lambda line: "X") == "\ufeffX\n\ufeff// " + STATEMENT
    )


def test_rewrite_refuses_a_fix_that_adds_lines():
    """a fix must return a single line"""
    with pytest.raises(ValueError):
        rewrite_prefetches(STATEMENT, lambda line: line + "\nmore")


# ---- the example: BES XML around the ActionScript ----


@pytest.fixture(name="example")
def fixture_example(monkeypatch):
    """examples/add_sha256_prefetch_fixlets.py, with a stand-in besapi"""
    # pylint: disable=import-outside-toplevel
    import importlib.util
    import os
    import sys
    import types

    monkeypatch.setitem(sys.modules, "besapi", types.ModuleType("besapi"))
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "examples",
        "add_sha256_prefetch_fixlets.py",
    )
    spec = importlib.util.spec_from_file_location("example_fixlets", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BES = (
    '<BES>\r\n<Task>\r\n<DefaultAction ID="Action1">\r\n'
    '<ActionScript MIMEType="application/x-Fixlet-Windows-Shell">' + STATEMENT + "\r\n"
    "createfile until END\r\n" + STATEMENT + "\r\nEND</ActionScript>\r\n"
    "</DefaultAction>\r\n"
    '<Action ID="Action2"><ActionScript MIMEType="x"><![CDATA[// '
    + STATEMENT
    + "\r\n"
    + "  "
    + STATEMENT
    + " // a&b\r\n]]></ActionScript></Action>\r\n"
    '<Action ID="Action3"><ActionScript>prefetch b.exe sha1:0 size:1 http://e.com/b?x=1&amp;y=2</ActionScript></Action>\r\n'
    "</Task>\r\n</BES>\r\n"
)


def test_example_rewrites_inside_each_actionscript(example):
    """first and last script lines are found, createfile bodies and comments
    are skipped, CDATA is used as is and escaped text is unescaped for the fix"""
    seen = []

    def fix(line):
        seen.append(line)
        return line + " sha256:X&Y"

    result = example.rewrite_bes_actionscripts(BES, fix)
    assert seen == [
        STATEMENT,
        STATEMENT + " // a&b",
        "prefetch b.exe sha1:0 size:1 http://e.com/b?x=1&y=2",
    ]
    assert result == (
        BES.replace(
            '">' + STATEMENT + "\r\n", '">' + STATEMENT + " sha256:X&amp;Y\r\n", 1
        )
        .replace(
            "  " + STATEMENT + " // a&b", "  " + STATEMENT + " // a&b sha256:X&Y", 1
        )
        .replace("y=2</Action", "y=2 sha256:X&amp;Y</Action", 1)
    )


def test_example_warns_on_a_mixed_action(example, capsys):
    """an action with statements and block items gets a warning"""
    bes = (
        "<ActionScript>%s\nbegin prefetch block\n%s\nend prefetch block</ActionScript>"
        % (
            STATEMENT,
            ITEM,
        )
    )
    example.rewrite_bes_actionscripts(bes, lambda line: None)
    assert "WARNING" in capsys.readouterr().out
