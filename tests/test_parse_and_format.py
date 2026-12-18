"""tests for prefetch_parse, prefetch_from_dictionary and prefetch_from_file"""

# pylint: disable=line-too-long

import hashlib

import pytest

from bigfix_prefetch import prefetch_from_dictionary, prefetch_from_file, prefetch_parse
from bigfix_prefetch.prefetch_parse import parse_prefetch

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
URL = "http://software.bigfix.com/download/redist/unzip-5.52.exe"
DICT = {
    "file_name": "unzip.exe",
    "file_size": "167936",
    "file_sha1": SHA1,
    "file_sha256": SHA256,
    "download_url": URL,
}
STATEMENT = "prefetch unzip.exe sha1:%s size:167936 %s sha256:%s" % (SHA1, URL, SHA256)
BLOCK = "add prefetch item name=unzip.exe sha1=%s size=167936 url=%s sha256=%s" % (
    SHA1,
    URL,
    SHA256,
)
FIELDS = ("file_name", "file_size", "file_sha1", "file_sha256", "download_url")


# --- parse_prefetch ---


@pytest.mark.parametrize(
    "text,prefetch_type", [(STATEMENT, "statement"), (BLOCK, "block")]
)
def test_parse_reads_every_field(text, prefetch_type):
    """statements and blocks parse into the same fields"""
    parsed = parse_prefetch(text)
    assert parsed["prefetch_type"] == prefetch_type
    assert parsed["raw_prefetch"] == text
    for field in FIELDS:
        assert parsed[field] == DICT[field], field


def test_parse_statement_without_sha256_warns():
    """sha256 is optional in a statement, with a warning"""
    with pytest.warns(UserWarning, match="sha256 is missing"):
        parsed = parse_prefetch(
            "prefetch unzip.exe sha1:%s size:167936 %s" % (SHA1, URL)
        )
    assert "file_sha256" not in parsed
    assert parsed["file_sha1"] == SHA1


def test_parse_block_without_sha1_or_sha256_warns():
    """sha1 and sha256 are each optional in a block, with warnings"""
    with pytest.warns(UserWarning) as record:
        parsed = parse_prefetch("add prefetch item name=a size=5 url=%s" % URL)
    messages = " ".join(str(w.message) for w in record)
    assert "missing sha1" in messages and "sha256 is missing" in messages
    assert "file_sha1" not in parsed and "file_sha256" not in parsed
    assert parsed["download_url"] == URL


def test_parse_keeps_query_string_in_url():
    """the url keeps its query string; only the name is separate"""
    parsed = parse_prefetch(
        "prefetch a.exe sha1:%s size:5 https://x.com/dl?id=1&b=2 sha256:%s"
        % (SHA1, SHA256)
    )
    assert parsed["download_url"] == "https://x.com/dl?id=1&b=2"
    assert parsed["file_name"] == "a.exe"


def test_parse_unrelated_text_has_no_fields():
    """text with no size is not parsed into fields"""
    assert parse_prefetch("hello world") == {"raw_prefetch": "hello world"}


def test_parse_main_prints_both_examples(capsys):
    """the module example parses a block and a statement"""
    prefetch_parse.main()
    out = capsys.readouterr().out
    assert "'prefetch_type': 'block'" in out
    assert "'prefetch_type': 'statement'" in out


# --- prefetch_from_dictionary ---


def test_format_statement_and_block():
    """a dictionary formats as a statement by default, or a block"""
    assert prefetch_from_dictionary.prefetch_from_dictionary(DICT) == STATEMENT
    assert prefetch_from_dictionary.prefetch_from_dictionary(DICT, "block") == BLOCK


def test_format_uses_prefetch_type_from_dictionary():
    """prefetch_type in the dictionary picks the format; an argument overrides it"""
    block_dict = dict(DICT, prefetch_type="block")
    assert prefetch_from_dictionary.prefetch_from_dictionary(block_dict) == BLOCK
    assert (
        prefetch_from_dictionary.prefetch_from_dictionary(block_dict, "statement")
        == STATEMENT
    )


def test_format_without_sha256():
    """sha256 is only appended when present"""
    no_sha256 = dict(DICT)
    del no_sha256["file_sha256"]
    statement = prefetch_from_dictionary.prefetch_from_dictionary(no_sha256)
    assert statement == "prefetch unzip.exe sha1:%s size:167936 %s" % (SHA1, URL)
    block = prefetch_from_dictionary.prefetch_from_dictionary(no_sha256, "block")
    assert block.endswith("url=" + URL)
    assert "sha256" not in statement + block


@pytest.mark.parametrize("prefetch_type", ["statement", "block"])
def test_format_then_parse_round_trips(prefetch_type):
    """parse(format(d)) gives back d"""
    text = prefetch_from_dictionary.prefetch_from_dictionary(DICT, prefetch_type)
    parsed = parse_prefetch(text)
    for field in FIELDS:
        assert parsed[field] == DICT[field]


def test_format_main_prints_statement_and_block(capsys):
    """the module example prints a statement then a block"""
    prefetch_from_dictionary.main()
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("prefetch unzip.exe ")
    assert lines[1].startswith("add prefetch item name=unzip.exe ")


# --- prefetch_from_file ---


def _expected(body, name, url="http://localhost/unknown", sha512=True):
    out = "prefetch %s sha1:%s size:%d %s sha256:%s" % (
        name,
        hashlib.sha1(body).hexdigest(),
        len(body),
        url,
        hashlib.sha256(body).hexdigest(),
    )
    if sha512:
        out += " sha512:" + hashlib.sha512(body).hexdigest()
    return out


def test_file_to_prefetch_without_sha512(tmp_path):
    """include_sha512=False gives the prefetch without sha512, as before 2.1.0"""
    path = tmp_path / "a.bin"
    path.write_bytes(b"hello")
    out = prefetch_from_file.file_to_prefetch(str(path), include_sha512=False)
    assert out == _expected(b"hello", "a.bin", sha512=False)


def test_file_to_prefetch_exact_output(tmp_path):
    """a file's prefetch has its name, size, hashes and the default url"""
    path = tmp_path / "a.bin"
    path.write_bytes(b"hello")
    assert prefetch_from_file.file_to_prefetch(str(path)) == _expected(
        b"hello", "a.bin"
    )


def test_file_to_prefetch_custom_url(tmp_path):
    """the url argument is used in the prefetch"""
    path = tmp_path / "a.bin"
    path.write_bytes(b"hello")
    out = prefetch_from_file.file_to_prefetch(str(path), "https://x.com/a.bin")
    assert out == _expected(b"hello", "a.bin", "https://x.com/a.bin")


def test_file_to_prefetch_multi_chunk(tmp_path):
    """a file larger than the read chunk hashes the same as reading it whole"""
    body = bytes(range(256)) * 1000  # 256 KB, many chunks
    path = tmp_path / "big.bin"
    path.write_bytes(body)
    assert prefetch_from_file.file_to_prefetch(str(path)) == _expected(body, "big.bin")


def test_file_to_prefetch_spaces_become_underscores(tmp_path):
    """spaces in the file name become underscores"""
    path = tmp_path / "my file.txt"
    path.write_bytes(b"x")
    assert prefetch_from_file.file_to_prefetch(str(path)).startswith(
        "prefetch my_file.txt "
    )


def test_file_to_prefetch_missing_file(tmp_path):
    """a missing file raises FileNotFoundError"""
    with pytest.raises(FileNotFoundError):
        prefetch_from_file.file_to_prefetch(str(tmp_path / "nope"))


def test_file_to_prefetch_main(tmp_path, capsys):
    """the module example prints the prefetch of the file given"""
    path = tmp_path / "a.bin"
    path.write_bytes(b"hello")
    prefetch_from_file.main(str(path))
    assert capsys.readouterr().out.strip() == _expected(b"hello", "a.bin")


# --- sha512 (#19) ---

# Lines a BigFix 11.0.7.61 client ran successfully (fixtures 135 and 137 in
# jgstew's site; see #19): LICENSE from this repo at a pinned commit.
L_URL = (
    "https://raw.githubusercontent.com/jgstew/bigfix_prefetch/"
    "09166318fc96aad8392bea59368b755065b96986/LICENSE"
)
L_SHA1 = "2582b9a45b46aa7cc464205f29324e25f2d925ac"
L_SHA256 = "f5c7a7e322ec3acba5045bccaba6ef704179c2878370264b04590112bb401fba"
L_SHA512 = (
    "4b37d7f8c9385fd1154912cf5e0210d86302817a539164f5640d6671fd95435f"
    "c477353dc605b5f41c8b1c0c1bcb9010d391a99aec97852754ed0e31ed9c2a03"
)
L_STATEMENT = "prefetch LICENSE.txt sha1:%s size:1063 %s sha256:%s sha512:%s" % (
    L_SHA1,
    L_URL,
    L_SHA256,
    L_SHA512,
)
L_BLOCK = (
    "add prefetch item name=LICENSE.txt sha1=%s size=1063 url=%s sha256=%s sha512=%s"
    % (L_SHA1, L_URL, L_SHA256, L_SHA512)
)


@pytest.mark.parametrize(
    "text,prefetch_type", [(L_STATEMENT, "statement"), (L_BLOCK, "block")]
)
def test_parse_sha512(text, prefetch_type):
    """sha512 is read from both spellings, and the other fields are unchanged"""
    parsed = parse_prefetch(text)
    assert parsed["prefetch_type"] == prefetch_type
    assert parsed["file_sha512"] == L_SHA512
    assert parsed["file_sha256"] == L_SHA256
    assert parsed["file_sha1"] == L_SHA1
    assert parsed["download_url"] == L_URL


@pytest.mark.parametrize("text", [STATEMENT, BLOCK])
def test_parse_without_sha512_has_no_key(text):
    """a line without sha512 parses as before: no file_sha512 key"""
    assert "file_sha512" not in parse_prefetch(text)


@pytest.mark.parametrize("text", [L_STATEMENT, L_BLOCK])
def test_sha512_round_trip(text):
    """parse then format gives the same line back, sha512 included"""
    assert (
        prefetch_from_dictionary.prefetch_from_dictionary(parse_prefetch(text)) == text
    )


def test_format_sha512_comes_after_sha256():
    """sha512 is written after sha256, in each spelling"""
    with_sha512 = dict(DICT, file_sha512="a" * 128)
    assert prefetch_from_dictionary.prefetch_from_dictionary(with_sha512) == (
        STATEMENT + " sha512:" + "a" * 128
    )
    assert prefetch_from_dictionary.prefetch_from_dictionary(with_sha512, "block") == (
        BLOCK + " sha512=" + "a" * 128
    )


def test_format_sha512_without_sha256():
    """sha512 is written even when there is no sha256"""
    only = {k: v for k, v in DICT.items() if k != "file_sha256"}
    only["file_sha512"] = "b" * 128
    assert prefetch_from_dictionary.prefetch_from_dictionary(only).endswith(
        "%s sha512:%s" % (URL, "b" * 128)
    )


@pytest.mark.parametrize(
    "text",
    [
        STATEMENT + " xsha512:" + "a" * 128,
        BLOCK + " xsha512=" + "a" * 128,
    ],
)
def test_parse_sha512_needs_a_word_boundary(text):
    """a token that only ends in sha512 (xsha512) is not read as sha512"""
    assert "file_sha512" not in parse_prefetch(text)
