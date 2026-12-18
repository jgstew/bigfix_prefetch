"""tests for prefetch_from_url (issue #21): TLS, timeout, size cap, cleanup

All offline: a local HTTP server on 127.0.0.1 or a stand-in for urlopen.
"""

import hashlib
import logging
import socket
import ssl
import sys
import time
import types
import urllib.error
import urllib.request

import pytest
from conftest import KNOWN_BYTES

from bigfix_prefetch import prefetch_from_dictionary, prefetch_from_url
from bigfix_prefetch.prefetch_from_url import (
    DownloadTooLargeError,
    InsecureRedirectError,
    filename_from_url,
    url_to_prefetch,
)

# --- filename_from_url ---


@pytest.mark.parametrize(
    "url,name",
    [
        ("http://x.com/a.exe", "a.exe"),
        ("http://x.com/dir/a.exe?x=1&y=2", "a.exe"),
        ("http://x.com/a.exe?", "a.exe"),
        ("http://x.com/dir/", ""),
    ],
)
def test_filename_from_url(url, name):
    """the name is the url's basename without any query string"""
    assert filename_from_url(url) == name


# --- download values (regression) ---


def test_download_values(server):
    """size and every hash are computed from the bytes served"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    result = url_to_prefetch(url + "?x=1", True)
    assert result == {
        "file_name": "a.exe",
        "file_size": len(KNOWN_BYTES),
        "file_sha1": hashlib.sha1(KNOWN_BYTES).hexdigest(),
        "file_sha256": hashlib.sha256(KNOWN_BYTES).hexdigest(),
        "file_md5": hashlib.md5(KNOWN_BYTES).hexdigest(),
        "file_sha512": hashlib.sha512(KNOWN_BYTES).hexdigest(),
        "download_url": url + "?x=1",
    }


def test_download_without_sha512(server):
    """include_sha512=False leaves file_sha512 out, so the prefetch has none"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    result = url_to_prefetch(url, True, include_sha512=False)
    assert "file_sha512" not in result
    assert result["file_sha256"] == hashlib.sha256(KNOWN_BYTES).hexdigest()
    assert "sha512" not in url_to_prefetch(url, include_sha512=False)


def test_download_statement_ends_with_sha512(server):
    """by default the generated statement ends with sha256 then sha512"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    assert url_to_prefetch(url).endswith(
        " sha256:%s sha512:%s"
        % (
            hashlib.sha256(KNOWN_BYTES).hexdigest(),
            hashlib.sha512(KNOWN_BYTES).hexdigest(),
        )
    )


def test_download_returns_statement_by_default(server):
    """without bool_return_dictionary the result is a prefetch statement"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    expected = prefetch_from_dictionary.prefetch_from_dictionary(
        url_to_prefetch(url, True)
    )
    assert url_to_prefetch(url) == expected
    assert expected.startswith("prefetch a.exe sha1:")


def test_download_multi_chunk_hashes(server):
    """a body larger than one read chunk is hashed in full"""
    body = bytes(range(256)) * 4096  # 1 MiB, more than the 384000-byte chunk
    url = server.serve("/big", body)
    result = url_to_prefetch(url, True)
    assert result["file_size"] == len(body)
    assert result["file_sha256"] == hashlib.sha256(body).hexdigest()


def test_download_http_error_raises(server):
    """an HTTP error is raised, not turned into a prefetch"""
    with pytest.raises(urllib.error.HTTPError):
        url_to_prefetch(server.base_url + "/missing", True)


# --- TLS ---


def test_tls_verified_by_default(fake_urlopen):
    """the default context checks the certificate and host name"""
    opener = fake_urlopen()
    url_to_prefetch("https://example.invalid/a.exe", True)
    assert opener.context.verify_mode == ssl.CERT_REQUIRED
    assert opener.context.check_hostname is True


def test_tls_explicit_opt_out(fake_urlopen):
    """verify_tls=False turns certificate checks off"""
    opener = fake_urlopen()
    url_to_prefetch("https://example.invalid/a.exe", True, verify_tls=False)
    assert opener.context.verify_mode == ssl.CERT_NONE
    assert opener.context.check_hostname is False


# --- redirects: no https -> http downgrade while TLS is verified ---


class _Closable:  # pylint: disable=too-few-public-methods
    """stands in for the redirect response body"""

    closed = False

    def close(self):
        """close"""
        self.closed = True


def _redirect(old_url, new_url):
    handler = prefetch_from_url.NoDowngradeRedirectHandler()
    body = _Closable()
    request = urllib.request.Request(old_url)
    return handler.redirect_request(request, body, 302, "Found", {}, new_url), body


@pytest.mark.parametrize(
    "new_url", ["http://example.invalid/b.exe", "ftp://example.invalid/b.exe"]
)
def test_redirect_handler_refuses_downgrade(new_url):
    """an https request redirected to a url that is not https is refused"""
    with pytest.raises(InsecureRedirectError) as err:
        _redirect("https://example.invalid/a.exe", new_url)
    assert new_url in str(err.value)


def test_redirect_handler_scheme_case_ignored():
    """HTTPS:// is still https, so a redirect from it to http is refused"""
    with pytest.raises(InsecureRedirectError):
        _redirect("HTTPS://example.invalid/a.exe", "HTTP://example.invalid/b.exe")


def test_redirect_handler_closes_refused_response():
    """the redirect response is closed when the redirect is refused"""
    handler = prefetch_from_url.NoDowngradeRedirectHandler()
    body = _Closable()
    request = urllib.request.Request("https://example.invalid/a.exe")
    with pytest.raises(InsecureRedirectError):
        handler.redirect_request(
            request, body, 302, "Found", {}, "http://example.invalid/b.exe"
        )
    assert body.closed


def test_redirect_handler_refuses_downgrade_without_body():
    """a refused redirect with no response body still raises cleanly"""
    handler = prefetch_from_url.NoDowngradeRedirectHandler()
    request = urllib.request.Request("https://example.invalid/a.exe")
    with pytest.raises(InsecureRedirectError):
        handler.redirect_request(
            request, None, 302, "Found", {}, "http://example.invalid/b.exe"
        )


@pytest.mark.parametrize(
    "old_url,new_url",
    [
        ("https://example.invalid/a.exe", "https://other.invalid/b.exe"),
        ("HTTPS://example.invalid/a.exe", "https://other.invalid/b.exe"),
        ("http://example.invalid/a.exe", "http://other.invalid/b.exe"),
        ("http://example.invalid/a.exe", "https://other.invalid/b.exe"),
    ],
)
def test_redirect_handler_allows_other_redirects(old_url, new_url):
    """https -> https and anything starting from http are followed"""
    new_request, body = _redirect(old_url, new_url)
    assert new_request.get_full_url() == new_url
    assert not body.closed


def _trusting(test_cert, monkeypatch):
    """make the verifying context trust test_cert (still CERT_REQUIRED)"""
    real_ssl_context = prefetch_from_url.ssl_context

    def ssl_context(verify_tls=True):
        ctx = real_ssl_context(verify_tls)
        if verify_tls:
            ctx.load_verify_locations(test_cert[0])
        return ctx

    monkeypatch.setattr(prefetch_from_url, "ssl_context", ssl_context)


def test_https_download_verified(https_server, test_cert, monkeypatch):
    """a real https download works with verification against a trusted cert"""
    _trusting(test_cert, monkeypatch)
    url = https_server.serve("/a.exe", KNOWN_BYTES)
    result = url_to_prefetch(url, True)
    assert result["file_sha256"] == hashlib.sha256(KNOWN_BYTES).hexdigest()


def test_https_untrusted_cert_rejected(https_server):
    """without trusting the test cert, verification rejects the server"""
    url = https_server.serve("/a.exe", KNOWN_BYTES)
    with pytest.raises(urllib.error.URLError) as err:
        url_to_prefetch(url, True)
    assert isinstance(err.value.reason, ssl.SSLError)


def test_https_to_http_redirect_refused(https_server, server, test_cert, monkeypatch):
    """a real https -> http redirect is refused and http is never requested"""
    _trusting(test_cert, monkeypatch)
    target = server.serve("/b.exe", KNOWN_BYTES)
    url = https_server.redirect("/a.exe", target)
    with pytest.raises(InsecureRedirectError):
        url_to_prefetch(url, True)
    assert https_server.requests == ["/a.exe"]
    assert server.requests == []


def test_https_to_http_redirect_partial_file_removed(
    https_server, server, test_cert, monkeypatch, tmp_path
):
    """a refused redirect leaves no saved file behind"""
    _trusting(test_cert, monkeypatch)
    url = https_server.redirect("/a.exe", server.serve("/b.exe", KNOWN_BYTES))
    path = tmp_path / "a.exe"
    with pytest.raises(InsecureRedirectError):
        url_to_prefetch(url, True, str(path))
    assert not path.exists()


def test_https_to_https_redirect_followed(https_server, test_cert, monkeypatch):
    """a real https -> https redirect is followed and verified"""
    _trusting(test_cert, monkeypatch)
    target = https_server.serve("/b.exe", KNOWN_BYTES)
    url = https_server.redirect("/a.exe", target)
    result = url_to_prefetch(url, True)
    assert result["file_size"] == len(KNOWN_BYTES)
    assert result["download_url"] == url
    assert https_server.requests == ["/a.exe", "/b.exe"]


def test_https_to_http_redirect_followed_when_opted_out(https_server, server):
    """with verify_tls=False https gives no protection, so the redirect is followed"""
    target = server.serve("/b.exe", KNOWN_BYTES)
    url = https_server.redirect("/a.exe", target)
    result = url_to_prefetch(url, True, verify_tls=False)
    assert result["file_sha1"] == hashlib.sha1(KNOWN_BYTES).hexdigest()
    assert server.requests == ["/b.exe"]


def test_http_to_http_redirect_followed(server):
    """plain http redirects still work"""
    url = server.redirect("/a.exe", server.serve("/b.exe", KNOWN_BYTES))
    assert url_to_prefetch(url, True)["file_size"] == len(KNOWN_BYTES)
    assert server.requests == ["/a.exe", "/b.exe"]


def test_ssl_context_adds_certifi_when_installed(monkeypatch, tmp_path):
    """certifi's bundle is loaded into the default context when importable"""
    loaded = []

    class FakeCertifi:  # pylint: disable=too-few-public-methods
        """certifi stand-in"""

        @staticmethod
        def where():
            """bundle path"""
            return str(tmp_path / "cacert.pem")

    original = ssl.SSLContext.load_verify_locations

    def recording(self, cafile=None, capath=None, cadata=None):
        # on Windows create_default_context() itself loads the system store
        # with cadata=...; let that through and record only CA files
        if cafile is None:
            return original(self, cafile, capath, cadata)
        loaded.append(cafile)
        return None

    monkeypatch.setitem(sys.modules, "certifi", FakeCertifi)
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", recording)
    ctx = prefetch_from_url.ssl_context()
    assert loaded == [str(tmp_path / "cacert.pem")]
    assert ctx.verify_mode == ssl.CERT_REQUIRED


def test_ssl_context_without_certifi(monkeypatch):
    """without certifi the system defaults are used and still verify"""
    monkeypatch.setitem(sys.modules, "certifi", None)  # import raises ImportError
    ctx = prefetch_from_url.ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_ssl_context_opt_out_does_not_load_certifi(monkeypatch):
    """verify_tls=False never touches certifi"""
    original = ssl.SSLContext.load_verify_locations

    def no_ca_file(self, cafile=None, capath=None, cadata=None):
        if cafile is not None:
            pytest.fail("certifi loaded with verification off")
        return original(self, cafile, capath, cadata)

    fake_certifi = types.SimpleNamespace(where=lambda: "/fake/cacert.pem")
    monkeypatch.setitem(sys.modules, "certifi", fake_certifi)
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", no_ca_file)
    assert prefetch_from_url.ssl_context(False).verify_mode == ssl.CERT_NONE


# --- timeout ---


def test_default_timeout_passed(fake_urlopen):
    """the default timeout is always given to urlopen"""
    opener = fake_urlopen()
    url_to_prefetch("http://x.invalid/a", True)
    assert opener.timeout == prefetch_from_url.DEFAULT_TIMEOUT == 60


def test_explicit_timeout_passed(fake_urlopen):
    """a timeout argument is given to urlopen"""
    opener = fake_urlopen()
    url_to_prefetch("http://x.invalid/a", True, timeout=7)
    assert opener.timeout == 7


def test_stalled_server_times_out(stall_url):
    """a server that never answers fails within the timeout instead of hanging"""
    start = time.time()
    with pytest.raises((socket.timeout, urllib.error.URLError, OSError)):
        url_to_prefetch(stall_url, True, timeout=1)
    assert time.time() - start < 10


# --- size cap ---


def test_exactly_max_size_is_allowed(fake_urlopen):
    """a download of exactly max_size bytes succeeds"""
    fake_urlopen(b"x" * 100)
    assert url_to_prefetch("http://x.invalid/a", True, max_size=100)["file_size"] == 100


def test_one_byte_over_max_size_fails(fake_urlopen):
    """max_size + 1 bytes fails"""
    fake_urlopen(b"x" * 101)
    with pytest.raises(DownloadTooLargeError):
        url_to_prefetch("http://x.invalid/a", True, max_size=100)


def test_reads_at_most_max_size_plus_one(fake_urlopen):
    """a large body is never read past max_size + 1 bytes"""
    opener = fake_urlopen(b"x" * (1024 * 1024))
    with pytest.raises(DownloadTooLargeError, match="larger than the 100 bytes"):
        url_to_prefetch("http://x.invalid/a", True, max_size=100)
    assert opener.responses[0].bytes_returned == 101
    assert max(opener.responses[0].read_sizes) <= 101


def test_content_length_too_large_fails_before_reading(fake_urlopen):
    """a Content-Length over the cap fails without reading the body"""
    opener = fake_urlopen(b"x" * 1000, headers={"Content-Length": "1000"})
    with pytest.raises(DownloadTooLargeError, match="Content-Length 1000"):
        url_to_prefetch("http://x.invalid/a", True, max_size=10)
    assert opener.responses[0].bytes_returned == 0


@pytest.mark.parametrize("header", [{}, {"Content-Length": "abc"}])
def test_missing_or_bad_content_length_still_capped(fake_urlopen, header):
    """without a usable Content-Length the cap is enforced while reading"""
    opener = fake_urlopen(b"x" * 1000, headers=header)
    with pytest.raises(DownloadTooLargeError):
        url_to_prefetch("http://x.invalid/a", True, max_size=10)
    assert opener.responses[0].bytes_returned == 11


def test_real_server_without_content_length_is_capped(server):
    """a real response with no Content-Length is stopped while streaming"""
    url = server.serve("/big", b"x" * (1024 * 1024), send_length=False)
    with pytest.raises(DownloadTooLargeError, match="download is larger"):
        url_to_prefetch(url, True, max_size=1000)


def test_default_cap_used_when_no_max_size(fake_urlopen, monkeypatch):
    """with no max_size, DEFAULT_MAX_SIZE applies"""
    assert prefetch_from_url.DEFAULT_MAX_SIZE == 10 * 1024**3
    monkeypatch.setattr(prefetch_from_url, "DEFAULT_MAX_SIZE", 50)
    fake_urlopen(b"x" * 51)
    with pytest.raises(DownloadTooLargeError, match="50 bytes"):
        url_to_prefetch("http://x.invalid/a", True)


def test_download_too_large_is_a_value_error():
    """DownloadTooLargeError can be caught as ValueError"""
    assert issubclass(DownloadTooLargeError, ValueError)


def test_response_closed(fake_urlopen):
    """the response is closed on success and on failure"""
    opener = fake_urlopen(b"x" * 10)
    url_to_prefetch("http://x.invalid/a", True)
    with pytest.raises(DownloadTooLargeError):
        url_to_prefetch("http://x.invalid/a", True, max_size=5)
    assert [r.closed for r in opener.responses] == [True, True]


# --- saving the file ---


def test_saves_file(server, tmp_path):
    """file_save_path receives the downloaded bytes"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    path = tmp_path / "saved.exe"
    url_to_prefetch(url, True, str(path))
    assert path.read_bytes() == KNOWN_BYTES


def test_existing_file_not_overwritten(server, tmp_path, caplog):
    """an existing file is left alone and a warning is logged"""
    url = server.serve("/a.exe", KNOWN_BYTES)
    path = tmp_path / "saved.exe"
    path.write_bytes(b"original")
    with caplog.at_level(logging.WARNING, logger="bigfix_prefetch"):
        result = url_to_prefetch(url, True, str(path))
    assert path.read_bytes() == b"original"
    assert result["file_size"] == len(KNOWN_BYTES)
    assert "file already exists" in caplog.text


def test_partial_file_removed_when_too_large(fake_urlopen, tmp_path):
    """a download stopped by the cap leaves no partial file"""
    fake_urlopen(b"x" * 1000)
    path = tmp_path / "saved.bin"
    with pytest.raises(DownloadTooLargeError):
        url_to_prefetch("http://x.invalid/a", True, str(path), max_size=10)
    assert not path.exists()


def test_partial_file_removed_when_connection_fails(fake_urlopen, tmp_path):
    """a failed connection leaves no empty file"""
    fake_urlopen(error=urllib.error.URLError("refused"))
    path = tmp_path / "saved.bin"
    with pytest.raises(urllib.error.URLError):
        url_to_prefetch("http://x.invalid/a", True, str(path))
    assert not path.exists()


def test_cleanup_failure_does_not_hide_error(fake_urlopen, tmp_path, monkeypatch):
    """if removing the partial file fails, the original error is still raised"""
    fake_urlopen(b"x" * 1000)

    def broken_remove(_path):
        raise PermissionError("cannot remove")

    monkeypatch.setattr(prefetch_from_url.os, "remove", broken_remove)
    with pytest.raises(DownloadTooLargeError):
        url_to_prefetch(
            "http://x.invalid/a", True, str(tmp_path / "saved.bin"), max_size=10
        )


# --- output and CLI ---


def test_no_stdout(fake_urlopen, capsys):
    """downloading prints nothing"""
    fake_urlopen()
    url_to_prefetch("http://x.invalid/a", True)
    assert capsys.readouterr().out == ""


def test_main_with_url_argument(fake_urlopen, monkeypatch, capsys):
    """run with one argument, it prints that url's prefetch"""
    fake_urlopen()
    monkeypatch.setattr(sys, "argv", ["prefetch_from_url", "http://x.invalid/a.exe"])
    prefetch_from_url.main()
    out = capsys.readouterr().out.strip()
    assert out.startswith(
        "prefetch a.exe sha1:" + hashlib.sha1(KNOWN_BYTES).hexdigest()
    )


def test_main_example(fake_urlopen, monkeypatch, capsys):
    """run with no argument, it prints the example as dict, statement and block"""
    opener = fake_urlopen()
    monkeypatch.setattr(sys, "argv", ["prefetch_from_url"])
    prefetch_from_url.main()
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("{") and "'file_name': 'unzip-5.52.exe'" in lines[0]
    assert lines[1].startswith("prefetch unzip-5.52.exe ")
    assert lines[2].startswith("add prefetch item name=unzip-5.52.exe ")
    assert all(call["url"].endswith("unzip-5.52.exe") for call in opener.calls)
