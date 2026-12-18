"""tests for `python -m bigfix_prefetch`, plus opt-in internet tests (--network)"""

import hashlib
import runpy
import ssl
import sys
import urllib.error

import pytest
from conftest import KNOWN_BYTES

import bigfix_prefetch
from bigfix_prefetch import prefetch


def _run_module(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["bigfix_prefetch"] + argv)
    return runpy.run_module("bigfix_prefetch", run_name="__main__", alter_sys=False)


def test_version_is_semver():
    """the package has a three-part version"""
    assert len(bigfix_prefetch.__version__.split(".")) == 3


def test_cli_file(tmp_path, monkeypatch, capsys):
    """given a file, the CLI prints its prefetch with the override url"""
    path = tmp_path / "a.bin"
    path.write_bytes(KNOWN_BYTES)
    _run_module(monkeypatch, [str(path), "--override-url", "https://x.com/a.bin"])
    out = capsys.readouterr().out.strip()
    assert out == (
        "prefetch a.bin sha1:%s size:5 https://x.com/a.bin sha256:%s sha512:%s"
        % (
            hashlib.sha1(KNOWN_BYTES).hexdigest(),
            hashlib.sha256(KNOWN_BYTES).hexdigest(),
            hashlib.sha512(KNOWN_BYTES).hexdigest(),
        )
    )


def test_cli_file_no_sha512(tmp_path, monkeypatch, capsys):
    """--no-sha512 prints the prefetch without sha512, as before 3.0.0"""
    path = tmp_path / "a.bin"
    path.write_bytes(KNOWN_BYTES)
    _run_module(
        monkeypatch,
        [str(path), "--override-url", "https://x.com/a.bin", "--no-sha512"],
    )
    out = capsys.readouterr().out.strip()
    assert out == "prefetch a.bin sha1:%s size:5 https://x.com/a.bin sha256:%s" % (
        hashlib.sha1(KNOWN_BYTES).hexdigest(),
        hashlib.sha256(KNOWN_BYTES).hexdigest(),
    )


def test_cli_url_sha512_default_and_opt_out(server, monkeypatch, capsys):
    """a url's prefetch ends with sha512 unless --no-sha512 is given"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    _run_module(monkeypatch, [url])
    out = capsys.readouterr().out.strip()
    assert out.endswith(" sha512:" + hashlib.sha512(KNOWN_BYTES).hexdigest())
    _run_module(monkeypatch, [url, "--no-sha512"])
    out = capsys.readouterr().out.strip()
    assert "sha512" not in out
    assert out.endswith(" sha256:" + hashlib.sha256(KNOWN_BYTES).hexdigest())


def test_cli_url(server, monkeypatch, capsys):
    """given a url, the CLI downloads it and prints its prefetch"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    _run_module(monkeypatch, [url])
    out = capsys.readouterr().out.strip()
    assert out.startswith(
        "prefetch a.exe sha1:" + hashlib.sha1(KNOWN_BYTES).hexdigest()
    )
    assert server.requests == ["/a.exe"]


def test_cli_verifies_tls_by_default(fake_urlopen, monkeypatch):
    """the CLI checks certificates unless told otherwise"""
    opener = fake_urlopen()
    _run_module(monkeypatch, ["https://example.invalid/a.exe"])
    assert opener.context.verify_mode == ssl.CERT_REQUIRED
    assert opener.context.check_hostname is True


def test_cli_insecure_turns_tls_checks_off(fake_urlopen, monkeypatch, capsys):
    """--insecure downloads without checking the certificate"""
    opener = fake_urlopen()
    _run_module(monkeypatch, ["--insecure", "https://example.invalid/a.exe"])
    assert opener.context.verify_mode == ssl.CERT_NONE
    assert opener.context.check_hostname is False
    assert capsys.readouterr().out.startswith("prefetch a.exe sha1:")


def test_cli_insecure_with_real_untrusted_https(https_server, monkeypatch, capsys):
    """a self-signed https server fails by default and works with --insecure"""
    url = https_server.serve("/a.exe", KNOWN_BYTES)
    with pytest.raises(urllib.error.URLError):
        _run_module(monkeypatch, [url])
    _run_module(monkeypatch, ["--insecure", url])
    assert capsys.readouterr().out.startswith(
        "prefetch a.exe sha1:" + hashlib.sha1(KNOWN_BYTES).hexdigest()
    )


def test_cli_help_mentions_insecure(monkeypatch, capsys):
    """--insecure is documented in --help"""
    with pytest.raises(SystemExit):
        _run_module(monkeypatch, ["--help"])
    assert "--insecure" in capsys.readouterr().out


def test_cli_rejects_missing_path(tmp_path, monkeypatch, capsys):
    """a path that is neither a readable file nor a url is an argument error"""
    with pytest.raises(SystemExit) as exit_info:
        _run_module(monkeypatch, [str(tmp_path / "nope")])
    assert exit_info.value.code == 2
    assert "invalid validate_filepath_or_url value" in capsys.readouterr().err


# --- opt-in: real internet downloads (python -m pytest --network) ---

UNZIP = {
    "file_name": "unzip.exe",
    "file_size": "167936",
    "file_sha1": "e1652b058195db3f5f754b7ab430652ae04a50b8",
    "file_sha256": "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a",
    "download_url": "http://software.bigfix.com/download/redist/unzip-5.52.exe",
}


@pytest.mark.network
def test_network_prefetch_unzip():
    """the real unzip download matches its known prefetch"""
    assert prefetch.prefetch(dict(UNZIP), False)["file_sha256"] == UNZIP["file_sha256"]


@pytest.mark.network
def test_network_add_sha256_unzip():
    """sha256 is added to the real unzip statement"""
    statement = "prefetch unzip.exe sha1:%s size:167936 %s" % (
        UNZIP["file_sha1"],
        UNZIP["download_url"],
    )
    assert prefetch.add_sha256_prefetch(statement) == (
        statement + " sha256:" + UNZIP["file_sha256"]
    )
