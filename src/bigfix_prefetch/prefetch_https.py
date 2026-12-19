#!/usr/bin/env python
"""Verified http -> https upgrade of a prefetch, and adding missing hashes in
the same download (#22).

upgrade_prefetch_to_https(prefetch) changes a prefetch's http:// URL to
https:// only when the https copy is provably the same file:

1. HEAD the https URL. Its Content-Length, when given, must equal the
   prefetch's size, so a wrong file is rejected before any download. A server
   that rejects HEAD (405, or another error status) is asked with a GET
   instead, still capped as below.
2. GET it, reading at most size + 1 bytes, with TLS verified. No redirect may
   leave https.
3. The size must match, and so must every hash the prefetch already has.

add_hashes_and_https(prefetch) does the same, and also adds a missing sha256
(and sha512, unless include_sha512=False) computed from that one download. If
the https copy fails any check, it falls back to adding the hashes over the
original URL, still checked against the size and the hashes the prefetch has,
and reports why https was not used.

Both return a dictionary:

    {"prefetch": the line, changed or not,
     "applied": [the fixes made, in order: "https", "sha256", "sha512"],
     "reasons": {fix: why it was not made}}

The check is only as strong as the hashes the line already has: on a line
with only a sha1, the upgrade and any added hash rest on that sha1.

Only the URL scheme and the added hashes change: the name, the spelling, the
other fields, the whitespace and a trailing `// comment` are kept as written.
A prefetch that is not a candidate (a {relevance substitution}, a nohash
item, no literal size, no hash to check the download against, a URL that is
not http or https, text the syntax does not define, or a line that does not
parse) is returned unchanged with a reason, and nothing is
downloaded.
"""

from __future__ import absolute_import

import re
import warnings
from hashlib import sha1, sha256, sha512
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request

from . import prefetch_from_url
from .prefetch_parse import (
    BLOCK_PREFIX_RE,
    NOHASH_PREFIX_RE,
    TOKEN_RE,
    field_name,
    parse_prefetch,
    split_line,
    strip_comment,
)
from .prefetch_validate import is_hex_hash, stray_tokens

HASHES = (("sha1", sha1), ("sha256", sha256), ("sha512", sha512))
HASH_LENGTHS = {"sha1": 40, "sha256": 64, "sha512": 128}
HTTP_RE = re.compile(r"http://", re.IGNORECASE)


class NotVerifiedError(ValueError):
    """the download does not match the prefetch, or could not be checked"""


def _result(prefetch, applied=None, reasons=None):
    """the dictionary both functions return"""
    return {
        "prefetch": prefetch,
        "applied": list(applied or []),
        "reasons": dict(reasons or {}),
    }


def _candidate(prefetch):  # pylint: disable=too-many-return-statements
    """(parsed prefetch, None) or (None, why it is not a candidate)"""
    if not prefetch or not isinstance(prefetch, str):
        return None, "not a prefetch line"
    if "{" in prefetch or "}" in prefetch:
        return None, "has a {relevance substitution}"
    if NOHASH_PREFIX_RE.match(prefetch):
        return None, "is a nohash prefetch item"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            parsed = parse_prefetch(prefetch)
    except AttributeError:
        return None, "could not be parsed"
    if "file_size" not in parsed:
        return None, "has no size"
    present = [name for name, _ in HASHES if "file_" + name in parsed]
    if not present:
        return None, "has no hash to check the download against"
    for name in present:
        if not is_hex_hash(parsed["file_" + name], HASH_LENGTHS[name]):
            return None, "has a malformed " + name
    if not re.match(r"https?://", parsed["download_url"], re.IGNORECASE):
        return None, "the URL is not http:// or https://"
    if stray_tokens(prefetch):
        # e.g. an empty `sha256:`: the hash the line shows may not be the one
        # that was checked, and an added hash could repeat a field
        return None, "has text its syntax does not define"
    return parsed, None


def _url_span(code):
    """(start, end) of the URL token the client reads, in the code part of a
    line (the same token parse_prefetch() reads)"""
    prefix = BLOCK_PREFIX_RE.match(code)
    if prefix:
        prefetch_type, tokens = "block", list(TOKEN_RE.finditer(code, prefix.end()))
    else:
        # after the command and the name, as split_line() reads a statement
        prefetch_type, tokens = "statement", list(TOKEN_RE.finditer(code))[2:]
    urls = [t for t in tokens if field_name(t.group(), prefetch_type) == "url"]
    # a statement's first URL is read (after the command and name); a block
    # item's last url=
    token = urls[0] if prefetch_type == "statement" else urls[-1]
    return token.start(), token.end()


def _with_https(prefetch):
    """the line with its URL's http:// changed to https://, nothing else"""
    code = strip_comment(prefetch)
    start, end = _url_span(code)
    token = HTTP_RE.sub("https://", code[start:end], count=1)
    return code[:start] + token + code[end:] + prefetch[len(code) :]


def _with_hashes(prefetch, added):
    """the line with `name:value` (or `name=value`) appended for each added
    hash, after the last field and before any trailing comment"""
    code = strip_comment(prefetch)
    prefetch_type, _ = split_line(code)
    separator = "=" if prefetch_type == "block" else ":"
    end = list(TOKEN_RE.finditer(code))[-1].end()
    text = "".join(" %s%s%s" % (name, separator, value) for name, value in added)
    return code[:end] + text + code[end:] + prefetch[len(code) :]


def _open(url, method, context, timeout):
    """open url with method through prefetch_from_url.open_url (no downgrade
    redirects while TLS is verified) and refuse a final URL that is not https
    when the request was https"""
    response = prefetch_from_url.open_url(
        Request(url, method=method), context=context, timeout=timeout
    )
    final = response.geturl()
    if url.lower().startswith("https://") and not final.lower().startswith("https://"):
        response.close()
        raise NotVerifiedError("redirected away from https to " + final)
    return response


def _check_length(response, size, url):
    """NotVerifiedError if the response's Content-Length is not size"""
    length = prefetch_from_url._content_length(  # pylint: disable=protected-access
        response
    )
    if length is not None and length != size:
        raise NotVerifiedError(
            "Content-Length %d is not the prefetch size %d: %s" % (length, size, url)
        )


def _head(url, size, context, timeout):
    """check url's Content-Length with HEAD; False if the server rejected the
    HEAD request, so the GET must check it"""
    try:
        response = _open(url, "HEAD", context, timeout)
    except HTTPError as err:
        # close() fails on an error with no body; newer Pythons give every
        # HTTPError a body, so which way this goes depends on the version
        if err.fp is not None:  # pragma: no branch
            err.close()
        return False
    try:
        _check_length(response, size, url)
    finally:
        response.close()
    return True


def _download(url, parsed, context, timeout):
    """{hash name: hex digest} of url's bytes, checked against the prefetch's
    size and every hash it has; NotVerifiedError if anything differs"""
    size = int(parsed["file_size"])
    hashes = [(name, make()) for name, make in HASHES]
    response = _open(url, "GET", context, timeout)
    try:
        _check_length(response, size, url)
        # pylint: disable=protected-access
        got = prefetch_from_url._read_response(
            response, size, url, [a_hash for _, a_hash in hashes]
        )
    except prefetch_from_url.DownloadTooLargeError as err:
        raise NotVerifiedError(str(err)) from err
    finally:
        response.close()
    if got != size:
        raise NotVerifiedError("download is %d bytes, not %d: %s" % (got, size, url))
    digests = dict((name, a_hash.hexdigest()) for name, a_hash in hashes)
    for name, _ in HASHES:
        expected = parsed.get("file_" + name)
        if expected is not None and expected.lower() != digests[name]:
            raise NotVerifiedError("%s does not match: %s" % (name, url))
    return digests


def _verified_https(parsed, context, timeout):
    """the digests of the https copy of an http prefetch's file, checked with
    HEAD first, then one capped GET"""
    https_url = HTTP_RE.sub("https://", parsed["download_url"], count=1)
    size = int(parsed["file_size"])
    _head(https_url, size, context, timeout)
    return _download(https_url, parsed, context, timeout)


def _why(err):
    """a short reason from a download error"""
    if isinstance(err, HTTPError):
        return "HTTP error %s: %s" % (err.code, err.filename)
    if isinstance(err, URLError):
        return "could not connect: %s" % (err.reason,)
    return str(err)


# OSError covers connection, timeout and TLS errors; HTTPException a reply
# http.client cannot read (a bad status line, an incomplete body)
DOWNLOAD_ERRORS = (NotVerifiedError, URLError, OSError, ValueError, HTTPException)


def upgrade_prefetch_to_https(
    prefetch, timeout=prefetch_from_url.DEFAULT_TIMEOUT, context=None
):
    """the prefetch with its http:// URL changed to https://, if the https copy
    is provably the same file (see the module docstring)

    context is the SSL context for the https download; by default it verifies
    certificates (prefetch_from_url.ssl_context()).
    """
    parsed, why = _candidate(prefetch)
    if parsed is None:
        return _result(prefetch, reasons={"https": "not a candidate: " + why})
    if not parsed["download_url"].lower().startswith("http://"):
        return _result(prefetch, reasons={"https": "the URL is not http://"})
    if context is None:
        context = prefetch_from_url.ssl_context()
    try:
        _verified_https(parsed, context, timeout)
    except DOWNLOAD_ERRORS as err:
        return _result(prefetch, reasons={"https": _why(err)})
    return _result(_with_https(prefetch), applied=["https"])


def add_hashes_and_https(
    prefetch,
    timeout=prefetch_from_url.DEFAULT_TIMEOUT,
    context=None,
    include_sha512=True,
):
    """the prefetch with a missing sha256 (and sha512, unless include_sha512 is
    False) added and its http:// URL changed to https://, from one download
    (see the module docstring)

    If the https copy fails a check, the hashes are added over the original
    URL instead, and reasons["https"] says why. If that fails too, the line
    is returned unchanged with a reason for each fix.
    """
    wanted = ["sha256"] + (["sha512"] if include_sha512 else [])
    parsed, why = _candidate(prefetch)
    if parsed is None:
        why = "not a candidate: " + why
        return _result(prefetch, reasons=dict((fix, why) for fix in ["https"] + wanted))
    missing = [name for name in wanted if "file_" + name not in parsed]
    if context is None:
        context = prefetch_from_url.ssl_context()

    reasons = dict((name, "already present") for name in wanted if name not in missing)
    digests = None
    line = prefetch
    applied = []
    if parsed["download_url"].lower().startswith("http://"):
        try:
            digests = _verified_https(parsed, context, timeout)
            line = _with_https(prefetch)
            applied.append("https")
        except DOWNLOAD_ERRORS as err:
            reasons["https"] = _why(err)
    else:
        reasons["https"] = "the URL is not http://"

    if digests is None and missing:
        try:
            digests = _download(parsed["download_url"], parsed, context, timeout)
        except DOWNLOAD_ERRORS as err:
            for name in missing:
                reasons[name] = _why(err)
            return _result(prefetch, reasons=reasons)

    if missing:
        line = _with_hashes(line, [(name, digests[name]) for name in missing])
        applied.extend(missing)
    return _result(line, applied, reasons)


def main():
    """Only called if this script is run directly"""
    print(
        add_hashes_and_https(
            "prefetch unzip.exe sha1:e1652b058195db3f5f754b7ab430652ae04a50b8 "
            "size:167936 http://software.bigfix.com/download/redist/unzip-5.52.exe"
        )
    )


# if called directly, then run this example:
if __name__ == "__main__":
    main()
