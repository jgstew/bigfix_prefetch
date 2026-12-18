"""tests for prefetch.prefetch and prefetch.add_sha256_prefetch

All offline: a local HTTP server on 127.0.0.1 or a stand-in for urlopen.
"""

import hashlib
import logging
import os
import ssl
import subprocess
import sys

import pytest
from conftest import KNOWN_BYTES, SRC_DIR, prefetch_dict_for

from bigfix_prefetch import prefetch as prefetch_module
from bigfix_prefetch import prefetch_from_url
from bigfix_prefetch.prefetch import add_sha256_prefetch, add_sha512_prefetch, prefetch

SHA1 = hashlib.sha1(KNOWN_BYTES).hexdigest()
SHA256 = hashlib.sha256(KNOWN_BYTES).hexdigest()
SHA512 = hashlib.sha512(KNOWN_BYTES).hexdigest()


@pytest.fixture(name="known")
def fixture_known(server):
    """a prefetch dict matching KNOWN_BYTES served at /a.exe"""
    return prefetch_dict_for(KNOWN_BYTES, server.serve("/a.exe", KNOWN_BYTES))


# --- prefetch(): verification ---


def test_match_returns_regenerated_dict(known):
    """a matching download returns the regenerated prefetch with sha256"""
    result = prefetch(dict(known), False)
    assert result["file_sha256"] == SHA256
    assert result["file_sha1"] == SHA1
    assert result["file_size"] == len(KNOWN_BYTES)
    assert result["download_url"] == known["download_url"]


@pytest.mark.parametrize(
    "field,value", [("file_sha1", "0" * 40), ("file_sha256", "0" * 64)]
)
def test_hash_mismatch_returns_none(known, field, value):
    """a wrong hash returns None"""
    assert prefetch(dict(known, **{field: value}), False) is None


def test_declared_size_larger_than_download_returns_none(known):
    """a download shorter than the declared size does not match"""
    assert prefetch(dict(known, file_size="6"), False) is None


def test_declared_size_smaller_than_download_returns_none(known):
    """a download longer than the declared size is stopped and does not match"""
    assert prefetch(dict(known, file_size="4"), False) is None


def test_uppercase_hashes_match(known):
    """upper-case hashes in the prefetch still match the download"""
    upper = dict(known, file_sha1=SHA1.upper(), file_sha256=SHA256.upper())
    assert prefetch(upper, False) is not None


@pytest.mark.parametrize(
    "template",
    [
        "prefetch a.exe sha1:{sha1} size:5 {url}",
        "prefetch a.exe sha1:{sha1} size:5 {url} sha256:{sha256}",
        "add prefetch item name=a.exe sha1={sha1} size=5 url={url}",
        "add prefetch item name=a.exe sha256={sha256} size=5 url={url}",
    ],
)
def test_string_inputs_match(known, template):
    """statements and blocks are parsed and verified"""
    text = template.format(sha1=SHA1, sha256=SHA256, url=known["download_url"])
    assert prefetch(text, False)["file_sha256"] == SHA256


def test_invalid_prefetch_raises(known):
    """an invalid prefetch raises before downloading"""
    with pytest.warns(UserWarning, match="bad prefetch"):
        with pytest.raises(AttributeError):
            prefetch(dict(known, file_sha1="z" * 40), False)


# --- prefetch(): size cap uses the declared size ---


def test_reads_at_most_declared_size_plus_one(fake_urlopen):
    """a server sending 1 MB for a size:5 prefetch is read for 6 bytes at most"""
    opener = fake_urlopen(b"x" * (1024 * 1024))
    known = prefetch_dict_for(KNOWN_BYTES, "http://x.invalid/a.exe")
    assert prefetch(known, False) is None
    assert opener.responses[0].bytes_returned == len(KNOWN_BYTES) + 1


def test_real_server_oversize_stopped(server, caplog):
    """a real oversize response fails verification and logs why"""
    url = server.serve("/big", b"x" * (1024 * 1024))
    with caplog.at_level(logging.ERROR, logger="bigfix_prefetch"):
        assert prefetch(prefetch_dict_for(KNOWN_BYTES, url), False) is None
    assert "larger than the 5 bytes allowed" in caplog.text


# --- prefetch(): TLS and timeout pass-through ---


def test_tls_not_verified_by_default(fake_urlopen):
    """prefetch() checks hashes, so TLS verification is off unless asked for"""
    opener = fake_urlopen()
    prefetch(prefetch_dict_for(KNOWN_BYTES, "https://x.invalid/a.exe"), False)
    assert opener.context.verify_mode == ssl.CERT_NONE


def test_tls_verified_when_asked(fake_urlopen):
    """verify_tls=True is passed through"""
    opener = fake_urlopen()
    prefetch(prefetch_dict_for(KNOWN_BYTES, "https://x.invalid/a.exe"), False, True)
    assert opener.context.verify_mode == ssl.CERT_REQUIRED
    assert opener.context.check_hostname is True


def test_timeout_passed_through(fake_urlopen):
    """the default and an explicit timeout reach urlopen"""
    opener = fake_urlopen()
    prefetch(prefetch_dict_for(KNOWN_BYTES, "http://x.invalid/a.exe"), False)
    assert opener.timeout == prefetch_from_url.DEFAULT_TIMEOUT
    prefetch(prefetch_dict_for(KNOWN_BYTES, "http://x.invalid/a.exe"), False, timeout=3)
    assert opener.timeout == 3


# --- prefetch(): name and saving ---


def test_given_name_kept(server):
    """the prefetch's own name is kept, not the url's"""
    url = server.serve("/other.exe", KNOWN_BYTES)
    assert (
        prefetch(prefetch_dict_for(KNOWN_BYTES, url, "myname.exe"), False)["file_name"]
        == "myname.exe"
    )


def test_url_name_used_when_none_given(server):
    """with no name, the url's basename without its query string is used"""
    url = server.serve("/other.exe", KNOWN_BYTES)
    unnamed = prefetch_dict_for(KNOWN_BYTES, url + "?q=1")
    del unnamed["file_name"]
    assert prefetch(unnamed, False)["file_name"] == "other.exe"


def test_save_file_uses_given_name(server, tmp_path, monkeypatch):
    """save_file=True saves under the prefetch's name in the current folder"""
    monkeypatch.chdir(tmp_path)
    url = server.serve("/other.exe", KNOWN_BYTES)
    assert prefetch(prefetch_dict_for(KNOWN_BYTES, url, "myname.exe"), True)
    assert (tmp_path / "myname.exe").read_bytes() == KNOWN_BYTES
    assert not (tmp_path / "other.exe").exists()


def test_save_file_uses_url_name_when_none_given(server, tmp_path, monkeypatch):
    """save_file=True with no name saves under the url's name"""
    monkeypatch.chdir(tmp_path)
    url = server.serve("/other.exe", KNOWN_BYTES)
    unnamed = prefetch_dict_for(KNOWN_BYTES, url)
    del unnamed["file_name"]
    assert prefetch(unnamed, True)
    assert (tmp_path / "other.exe").read_bytes() == KNOWN_BYTES


def test_save_file_uses_file_path(server, tmp_path):
    """a file_path key decides where the file is saved"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    target = tmp_path / "sub.bin"
    known = dict(prefetch_dict_for(KNOWN_BYTES, url), file_path=str(target))
    assert prefetch(known, True)
    assert target.read_bytes() == KNOWN_BYTES


# --- prefetch(): output ---


def test_no_stdout(known, capsys):
    """nothing is printed to stdout on a match, a mismatch, or a size problem"""
    prefetch(dict(known), False)
    prefetch(dict(known, file_sha1="0" * 40), False)
    prefetch(dict(known, file_size="4"), False)
    add_sha256_prefetch(dict(known))
    assert capsys.readouterr().out == ""


def test_no_log_output_when_app_does_not_configure_logging(known, test_pip):
    """in a plain python process, library errors stay silent

    Runs in a subprocess because pytest's log capture attaches handlers that
    would hide python's last-resort stderr output, so an in-process check
    could not fail. Without the package's NullHandler this prints the errors.
    """
    script = (
        "from bigfix_prefetch.prefetch import prefetch\n"
        "known = %r\n"
        "assert prefetch(dict(known, file_sha1='0' * 40), False) is None\n"
        "assert prefetch(dict(known, file_size='4'), False) is None\n"
        "print('ran')\n"
    ) % (known,)
    env = dict(os.environ)
    if not test_pip:
        env["PYTHONPATH"] = SRC_DIR + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        # the hash comparisons also emit UserWarnings by design; this test is
        # only about logging, so those are ignored
        [sys.executable, "-W", "ignore::UserWarning", "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ran"
    assert result.stderr == ""


def test_mismatch_logged(known, caplog):
    """a mismatch is logged at ERROR for apps that configure logging"""
    with caplog.at_level(logging.ERROR, logger="bigfix_prefetch"):
        prefetch(dict(known, file_sha1="0" * 40), False)
    assert "prefetches do not match" in caplog.text


def test_library_logger_has_null_handler():
    """the package logger has a NullHandler"""
    handlers = logging.getLogger("bigfix_prefetch").handlers
    assert any(isinstance(h, logging.NullHandler) for h in handlers)


# --- add_sha256_prefetch ---


def test_add_sha256_to_statement(known):
    """a statement keeps its spelling and gains the right sha256"""
    text = "prefetch a.exe sha1:%s size:5 %s" % (SHA1, known["download_url"])
    assert add_sha256_prefetch(text) == text + " sha256:%s sha512:%s" % (SHA256, SHA512)
    assert add_sha256_prefetch(text, include_sha512=False) == text + " sha256:" + SHA256


def test_add_sha256_to_block(known):
    """a block keeps its spelling and gains the right sha256"""
    text = "add prefetch item name=a.exe sha1=%s size=5 url=%s" % (
        SHA1,
        known["download_url"],
    )
    assert add_sha256_prefetch(text) == text + " sha256=%s sha512=%s" % (SHA256, SHA512)
    assert add_sha256_prefetch(text, include_sha512=False) == text + " sha256=" + SHA256


def test_add_sha256_to_dict(known):
    """a dict input gives a statement, or a block when it says so"""
    no_sha256 = dict(known)
    del no_sha256["file_sha256"]
    assert add_sha256_prefetch(dict(no_sha256)).endswith(
        " sha256:%s sha512:%s" % (SHA256, SHA512)
    )
    assert add_sha256_prefetch(dict(no_sha256, prefetch_type="block")).startswith(
        "add prefetch item name=a.exe "
    )


def test_add_sha256_keeps_given_name(server):
    """the name in the prefetch is kept, not the url's basename"""
    url = server.serve("/other.exe", KNOWN_BYTES)
    out = add_sha256_prefetch("prefetch myname.exe sha1:%s size:5 %s" % (SHA1, url))
    assert out.startswith("prefetch myname.exe ")


def test_add_sha256_url_containing_file_size(server):
    """a url containing 'file_size' is still read as a string prefetch"""
    url = server.serve("/file_size.exe", KNOWN_BYTES)
    out = add_sha256_prefetch("prefetch a.exe sha1:%s size:5 %s" % (SHA1, url))
    assert out.endswith(" sha256:%s sha512:%s" % (SHA256, SHA512))


def test_add_sha256_mismatch_raises(known):
    """a download that does not match raises ValueError"""
    text = "prefetch a.exe sha1:%s size:5 %s" % ("0" * 40, known["download_url"])
    with pytest.raises(ValueError, match="does not match"):
        add_sha256_prefetch(text)


def test_add_sha256_tls_default_off_and_opt_in(fake_urlopen):
    """add_sha256_prefetch passes verify_tls through, off by default"""
    opener = fake_urlopen()
    text = "prefetch a.exe sha1:%s size:5 https://x.invalid/a.exe" % SHA1
    add_sha256_prefetch(text)
    assert opener.context.verify_mode == ssl.CERT_NONE
    add_sha256_prefetch(text, verify_tls=True)
    assert opener.context.verify_mode == ssl.CERT_REQUIRED


def test_main_runs_example(fake_urlopen, capsys):
    """the module example verifies its unzip prefetch (here against other bytes)"""
    opener = fake_urlopen()
    assert prefetch_module.main() is None
    assert opener.calls[0]["url"].endswith("unzip-5.52.exe")
    assert capsys.readouterr().out.strip() == "None"


# --- add_sha512_prefetch ---


def test_add_sha512_to_statement_with_sha256(known):
    """a statement with sha256 gains sha512 after it, nothing else changes"""
    text = "prefetch a.exe sha1:%s size:5 %s sha256:%s" % (
        SHA1,
        known["download_url"],
        SHA256,
    )
    assert add_sha512_prefetch(text) == text + " sha512:" + SHA512


def test_add_sha512_to_block_with_sha256(known):
    """a block item with sha256 gains sha512= after it"""
    text = "add prefetch item name=a.exe sha1=%s size=5 url=%s sha256=%s" % (
        SHA1,
        known["download_url"],
        SHA256,
    )
    assert add_sha512_prefetch(text) == text + " sha512=" + SHA512


def test_add_sha512_adds_missing_sha256_too(known):
    """a sha1-only statement gains both sha256 and sha512"""
    text = "prefetch a.exe sha1:%s size:5 %s" % (SHA1, known["download_url"])
    assert add_sha512_prefetch(text) == text + " sha256:%s sha512:%s" % (
        SHA256,
        SHA512,
    )


def test_add_sha512_keeps_existing_sha512(known):
    """a prefetch that already has the right sha512 comes back unchanged"""
    text = "prefetch a.exe sha1:%s size:5 %s sha256:%s sha512:%s" % (
        SHA1,
        known["download_url"],
        SHA256,
        SHA512,
    )
    assert add_sha512_prefetch(text) == text
    assert add_sha256_prefetch(text, include_sha512=False) == text


def test_add_sha512_mismatch_raises(known):
    """a download that does not match the sha1 raises ValueError naming sha512"""
    text = "prefetch a.exe sha1:%s size:5 %s" % ("0" * 40, known["download_url"])
    with pytest.raises(ValueError, match="sha512 not added"):
        add_sha512_prefetch(text)


def test_wrong_sha512_is_caught(known):
    """a wrong sha512 next to a right sha1 and sha256 fails the check.

    BigFix itself does not catch this (jgstew/bigfix_prefetch#19), so the
    library must.
    """
    text = "prefetch a.exe sha1:%s size:5 %s sha256:%s sha512:%s" % (
        SHA1,
        known["download_url"],
        SHA256,
        "0" * 128,
    )
    assert prefetch(text, save_file=False) is None
    with pytest.raises(ValueError, match="does not match"):
        add_sha512_prefetch(text)


def test_prefetch_result_has_sha512_unless_opted_out(known):
    """prefetch() returns file_sha512 by default, and not with include_sha512=False"""
    assert prefetch(dict(known), save_file=False)["file_sha512"] == SHA512
    result = prefetch(dict(known), save_file=False, include_sha512=False)
    assert "file_sha512" not in result
