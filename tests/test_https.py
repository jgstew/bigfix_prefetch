"""tests for the verified http -> https upgrade and the combined fix (#22)

All offline: a routing stand-in for prefetch_from_url.open_url serves each
URL and method, and records every request, so a test can count downloads and
see that no request was made at all.
"""

# pylint: disable=line-too-long,redefined-outer-name,unused-argument
# pylint: disable=use-implicit-booleaness-not-comparison
# (the web fixture is often used only to block real requests, and an exact
# `== []` shows the expected result)

import hashlib
import http.client
import io
import ssl
from email.message import Message
from urllib.error import HTTPError, URLError

import pytest

from bigfix_prefetch import prefetch_from_url, prefetch_https
from bigfix_prefetch.prefetch_https import (
    add_hashes_and_https,
    upgrade_prefetch_to_https,
)

BODY = b"hello prefetch"
SIZE = len(BODY)
SHA1 = hashlib.sha1(BODY).hexdigest()
SHA256 = hashlib.sha256(BODY).hexdigest()
SHA512 = hashlib.sha512(BODY).hexdigest()
HTTP = "http://e.com/a.exe"
HTTPS = "https://e.com/a.exe"

STATEMENT = "prefetch a.exe sha1:%s size:%d %s sha256:%s" % (SHA1, SIZE, HTTP, SHA256)
BLOCK = "add prefetch item name=a.exe sha1=%s size=%d url=%s sha256=%s" % (
    SHA1,
    SIZE,
    HTTP,
    SHA256,
)


class Response:
    """a urlopen response stand-in"""

    def __init__(self, url, body, length) -> None:
        self._body = io.BytesIO(body)
        self.url = url
        self.headers = Message()
        if length is not None:
            self.headers["Content-Length"] = str(length)
        self.bytes_read = 0
        self.closed = False

    def read(self, amount=-1):
        """read like a socket file"""
        data = self._body.read(amount)
        self.bytes_read += len(data)
        return data

    def info(self):
        """headers"""
        return self.headers

    def geturl(self):
        """the final URL, after any redirects"""
        return self.url

    def close(self):
        """close"""
        self.closed = True


class Web:
    """serves (method, url) -> body, error status or redirect; records requests"""

    def __init__(self) -> None:
        self.pages = {}
        self.requests = []
        self.responses = []

    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def serve(self, url, body=BODY, length="auto", head=True, final=None):
        """serve body at url for GET, and for HEAD unless head is a status"""
        length = len(body) if length == "auto" else length
        self.pages[("GET", url)] = (body, length, final)
        if head is True:
            self.pages[("HEAD", url)] = (b"", length, final)
        elif head:
            self.pages[("HEAD", url)] = head

    def fail(self, url, status):
        """answer both methods at url with an HTTP error status"""
        self.pages[("GET", url)] = status
        self.pages[("HEAD", url)] = status

    def __call__(self, request, context=None, timeout=None):
        method, url = request.get_method(), request.full_url
        self.requests.append((method, url))
        page = self.pages.get((method, url))
        if page is None:
            raise URLError("no route to " + url)
        if isinstance(page, int):
            raise HTTPError(url, page, "error", Message(), None)
        body, length, final = page
        response = Response(final or url, body, length)
        self.responses.append(response)
        return response

    def count(self, method):
        """how many requests used method"""
        return len([r for r in self.requests if r[0] == method])


@pytest.fixture
def web(monkeypatch):
    """the routing stand-in for open_url"""
    stand_in = Web()
    monkeypatch.setattr(prefetch_from_url, "open_url", stand_in)
    return stand_in


# ---- upgrade_prefetch_to_https() ----


@pytest.mark.parametrize("line", [STATEMENT, BLOCK])
def test_upgrade_changes_only_the_scheme(web, line):
    """1. a matching https copy: the scheme changes and nothing else"""
    web.serve(HTTPS)
    result = upgrade_prefetch_to_https(line)
    assert result == {
        "prefetch": line.replace(HTTP, HTTPS),
        "applied": ["https"],
        "reasons": {},
    }
    assert web.requests == [("HEAD", HTTPS), ("GET", HTTPS)]


def test_upgrade_keeps_whitespace_case_and_comment(web):
    """only the five characters of the scheme change"""
    line = "Prefetch  a.exe\tSHA1:%s size:%d HTTP://e.com/a.exe // note http://x" % (
        SHA1.upper(),
        SIZE,
    )
    web.serve(HTTPS)
    result = upgrade_prefetch_to_https(line)
    assert result["prefetch"] == line.replace("HTTP://e.com", "https://e.com")


def test_upgrade_rejects_a_content_length_before_any_get(web):
    """2. a different Content-Length on HEAD: rejected with no GET"""
    web.serve(HTTPS, length=SIZE + 1)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["prefetch"] == STATEMENT
    assert result["applied"] == []
    assert "Content-Length" in result["reasons"]["https"]
    assert web.requests == [("HEAD", HTTPS)]


@pytest.mark.parametrize("head", [True, 405])
def test_upgrade_rejects_a_redirect_away_from_https(web, head):
    """3. HEAD or GET ending on http://: rejected"""
    web.serve(HTTPS, head=head, final=HTTP)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["applied"] == []
    assert "away from https" in result["reasons"]["https"]
    assert web.count("GET") <= 1


def test_upgrade_reads_at_most_size_plus_one(web):
    """4. a longer body with no Content-Length: at most size + 1 bytes read"""
    web.serve(HTTPS, body=BODY + b"x" * 10000, length=None)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["applied"] == []
    assert "larger than" in result["reasons"]["https"]
    assert web.responses[-1].bytes_read <= SIZE + 1


def test_upgrade_rejects_a_shorter_body(web):
    """4. a shorter body: rejected"""
    web.serve(HTTPS, body=BODY[:-1], length=None)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["reasons"]["https"].startswith("download is %d bytes" % (SIZE - 1))


def test_upgrade_rejects_a_different_get_content_length(web):
    """a GET Content-Length that differs is rejected before reading"""
    web.serve(HTTPS, head=405, length=SIZE + 5)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert "Content-Length" in result["reasons"]["https"]
    assert web.responses[-1].bytes_read == 0


@pytest.mark.parametrize(
    "line",
    [
        STATEMENT.replace(SHA256, "0" * 64),
        STATEMENT.replace(SHA1, "0" * 40),
        STATEMENT + " sha512:" + "0" * 128,
    ],
)
def test_upgrade_needs_every_hash_to_match(web, line):
    """5. one hash wrong, the others right: rejected"""
    web.serve(HTTPS, body=BODY)
    result = upgrade_prefetch_to_https(line)
    assert result["applied"] == []
    assert "does not match" in result["reasons"]["https"]


@pytest.mark.parametrize(
    "line, why",
    [
        ("prefetch a.exe sha1:{x} size:{y} " + HTTP, "relevance"),
        ("add nohash prefetch item name=a.exe url=" + HTTP, "nohash"),
        ("prefetch a.exe sha1:%s %s" % (SHA1, HTTP), "no size"),
        ("prefetch a.exe size:5 " + HTTP, "no hash"),
        ("prefetch a.exe sha1:%s size:5x %s" % (SHA1, HTTP), "could not be parsed"),
        ("prefetch a.exe sha1:%s! size:5 %s" % (SHA1, HTTP), "malformed sha1"),
        (
            "prefetch a.exe sha1:%s size:5 %s sha256:x" % (SHA1, HTTP),
            "malformed sha256",
        ),
        ("", "not a prefetch"),
        (None, "not a prefetch"),
    ],
)
def test_not_a_candidate_makes_no_request(web, line, why):
    """6. not a candidate: no network call at all"""
    result = upgrade_prefetch_to_https(line)
    assert result["prefetch"] == line
    assert why in result["reasons"]["https"]
    combined = add_hashes_and_https(line)
    assert combined["prefetch"] == line
    assert set(combined["reasons"]) == {"https", "sha256", "sha512"}
    assert web.requests == []


def test_upgrade_leaves_an_https_line_alone(web):
    """an https prefetch is not a candidate for the upgrade"""
    line = STATEMENT.replace(HTTP, HTTPS)
    result = upgrade_prefetch_to_https(line)
    assert result["reasons"] == {"https": "the URL is not http://"}
    assert web.requests == []


@pytest.mark.parametrize("status", [404, 500])
def test_upgrade_reports_an_http_error(web, status):
    """an error status on GET (after a rejected HEAD) is a reason"""
    web.fail(HTTPS, status)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["reasons"]["https"].startswith("HTTP error %d" % status)


def test_upgrade_reports_a_connection_failure(web):
    """no https server at all is a reason, not an exception"""
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["reasons"]["https"].startswith("could not connect")


def test_upgrade_uses_a_verifying_context_by_default(monkeypatch):
    """the default SSL context verifies certificates"""
    seen = []

    def opener(request, context=None, timeout=None):
        seen.append((context, timeout))
        raise URLError("offline")

    monkeypatch.setattr(prefetch_from_url, "open_url", opener)
    upgrade_prefetch_to_https(STATEMENT, timeout=7)
    context, timeout = seen[0]
    assert context.check_hostname is True and timeout == 7


def test_upgrade_block_with_repeated_url_is_not_a_candidate(web):
    """a repeated url= leaves an earlier copy as stray text, so the line is
    left for a person"""
    line = BLOCK.replace("url=", "url=http://old.com/x url=")
    web.serve(HTTPS)
    result = upgrade_prefetch_to_https(line)
    assert result["prefetch"] == line
    assert "syntax does not define" in result["reasons"]["https"]
    assert web.requests == []


# ---- add_hashes_and_https() ----

NO_SHA256 = "prefetch a.exe sha1:%s size:%d %s" % (SHA1, SIZE, HTTP)
NO_SHA256_BLOCK = "add prefetch item name=a.exe sha1=%s size=%d url=%s" % (
    SHA1,
    SIZE,
    HTTP,
)


def test_combined_one_download(web):
    """7. https good: exactly one download, https and both hashes added"""
    web.serve(HTTPS)
    result = add_hashes_and_https(NO_SHA256)
    assert result == {
        "prefetch": "prefetch a.exe sha1:%s size:%d %s sha256:%s sha512:%s"
        % (SHA1, SIZE, HTTPS, SHA256, SHA512),
        "applied": ["https", "sha256", "sha512"],
        "reasons": {},
    }
    assert web.count("GET") == 1


def test_combined_block_spelling_and_comment(web):
    """10. a block item keeps its spelling, name and trailing comment"""
    web.serve(HTTPS)
    result = add_hashes_and_https(NO_SHA256_BLOCK + "  // note", include_sha512=False)
    assert result["prefetch"] == (
        "add prefetch item name=a.exe sha1=%s size=%d url=%s sha256=%s  // note"
        % (SHA1, SIZE, HTTPS, SHA256)
    )
    assert result["applied"] == ["https", "sha256"]


def test_combined_falls_back_to_http(web):
    """8. https copy wrong: sha256 added over http, with the https reason"""
    web.serve(HTTPS, body=b"something else")
    web.serve(HTTP)
    result = add_hashes_and_https(NO_SHA256)
    assert result["prefetch"] == NO_SHA256 + " sha256:%s sha512:%s" % (SHA256, SHA512)
    assert result["applied"] == ["sha256", "sha512"]
    assert set(result["reasons"]) == {"https"}
    assert ("GET", HTTP) in web.requests


def test_combined_http_fallback_still_checks_sha1(web):
    """8. the http download is checked against size and sha1 too"""
    web.serve(HTTP, body=b"x" * SIZE)
    result = add_hashes_and_https(NO_SHA256)
    assert result["prefetch"] == NO_SHA256
    assert result["applied"] == []
    assert "sha1 does not match" in result["reasons"]["sha256"]


def test_combined_both_routes_fail(web):
    """9. both fail: unchanged, with a reason for each fix"""
    result = add_hashes_and_https(NO_SHA256)
    assert result["prefetch"] == NO_SHA256
    assert result["applied"] == []
    assert set(result["reasons"]) == {"https", "sha256", "sha512"}


def test_combined_nothing_missing_only_upgrades(web):
    """a line with sha256 and sha512 only gets the upgrade"""
    line = STATEMENT + " sha512:" + SHA512
    web.serve(HTTPS)
    result = add_hashes_and_https(line)
    assert result["prefetch"] == line.replace(HTTP, HTTPS)
    assert result["applied"] == ["https"]
    assert result["reasons"] == {
        "sha256": "already present",
        "sha512": "already present",
    }


def test_combined_nothing_missing_and_https_fails(web):
    """nothing to add and no https: unchanged, with no http download"""
    line = STATEMENT + " sha512:" + SHA512
    result = add_hashes_and_https(line)
    assert result["prefetch"] == line
    assert web.requests == [("HEAD", HTTPS)]  # no http download


def test_combined_on_an_https_line_adds_hashes(web):
    """an https line gets its missing hashes from one download"""
    line = NO_SHA256.replace(HTTP, HTTPS)
    web.serve(HTTPS)
    result = add_hashes_and_https(line, include_sha512=False)
    assert result["prefetch"] == line + " sha256:" + SHA256
    assert result["applied"] == ["sha256"]
    assert result["reasons"] == {"https": "the URL is not http://"}
    assert web.requests == [("GET", HTTPS)]


def test_exported_and_main(web, capsys):
    """the module is exported, and main() prints a result"""
    # pylint: disable=import-outside-toplevel
    import bigfix_prefetch

    assert bigfix_prefetch.prefetch_https is prefetch_https
    prefetch_https.main()
    assert "reasons" in capsys.readouterr().out


def test_a_given_context_is_used(monkeypatch):
    """an SSL context passed in is the one every request uses"""
    seen = []

    def opener(request, context=None, timeout=None):
        seen.append(context)
        raise URLError("offline")

    monkeypatch.setattr(prefetch_from_url, "open_url", opener)
    context = prefetch_from_url.ssl_context(verify_tls=True)
    upgrade_prefetch_to_https(STATEMENT, context=context)
    add_hashes_and_https(NO_SHA256, context=context)
    assert seen and all(used is context for used in seen)


# ---- review of PR #40 ----


def test_a_name_with_a_url_is_not_rewritten(web):
    """the URL the client reads changes, not a name that contains ://"""
    line = "prefetch http://x/name sha1:%s size:%d %s" % (SHA1, SIZE, HTTP)
    web.serve(HTTPS)
    result = upgrade_prefetch_to_https(line)
    assert result["prefetch"] == "prefetch http://x/name sha1:%s size:%d %s" % (
        SHA1,
        SIZE,
        HTTPS,
    )
    assert result["applied"] == ["https"]


@pytest.mark.parametrize(
    "error",
    [
        http.client.BadStatusLine("GARBAGE"),
        http.client.IncompleteRead(b"x", 5),
        http.client.LineTooLong("header line"),
        http.client.HTTPException("got more than 100 headers"),
    ],
)
def test_an_unreadable_reply_is_a_reason(monkeypatch, error):
    """an http.client error is a reason, not an exception for the caller"""

    def opener(request, context=None, timeout=None):
        raise error

    monkeypatch.setattr(prefetch_from_url, "open_url", opener)
    result = add_hashes_and_https(NO_SHA256)
    assert result["prefetch"] == NO_SHA256
    assert set(result["reasons"]) == {"https", "sha256", "sha512"}


def test_reasons_complete_when_the_fallback_fails(web):
    """a hash already present is reported even when both routes fail"""
    web.fail(HTTPS, 404)
    web.fail(HTTP, 404)
    result = add_hashes_and_https(STATEMENT)
    assert result["reasons"]["sha256"] == "already present"
    assert set(result["reasons"]) == {"https", "sha256", "sha512"}


def test_a_rejected_head_is_closed(web, monkeypatch):
    """the HTTPError of a rejected HEAD is closed"""
    closed = []

    class Closing(HTTPError):  # pylint: disable=too-many-ancestors
        """an HTTPError that records close()"""

        def close(self):
            closed.append(True)

    def opener(request, context=None, timeout=None):
        if request.get_method() == "HEAD":
            raise Closing(HTTPS, 405, "no", Message(), io.BytesIO(b""))
        return web(request)

    web.serve(HTTPS)
    monkeypatch.setattr(prefetch_from_url, "open_url", opener)
    result = upgrade_prefetch_to_https(STATEMENT)
    assert result["applied"] == ["https"] and closed == [True]


@pytest.mark.parametrize(
    "line, why",
    [
        (
            "add prefetch item name=a.exe sha1=%s size=%d url=file:///etc/a"
            % (SHA1, SIZE),
            "not http:// or https://",
        ),
        (STATEMENT + " sha512:", "syntax does not define"),
        (STATEMENT + " extra", "syntax does not define"),
    ],
)
def test_more_lines_that_are_not_candidates(web, line, why):
    """other schemes and stray text: no request"""
    assert why in add_hashes_and_https(line)["reasons"]["https"]
    assert web.requests == []


def test_real_redirect_to_http_is_refused(https_server, test_cert):
    """the real opener refuses an https -> http redirect, and it is a reason"""
    context = ssl.create_default_context(cafile=test_cert[0])
    url = https_server.redirect("/a.exe", "http://127.0.0.1:1/a.exe")
    with pytest.raises(prefetch_https.DOWNLOAD_ERRORS):
        prefetch_https._open(url, "GET", context, 5)  # pylint: disable=protected-access
