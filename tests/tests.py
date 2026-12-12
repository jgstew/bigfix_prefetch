"""test bigfix_prefetch"""

# pylint: disable=import-error,wildcard-import,undefined-variable,wrong-import-position,unused-wildcard-import

import argparse
import os.path
import sys

# don't create bytecode for tests because it is cluttery in python2
sys.dont_write_bytecode = True

# https://stackoverflow.com/questions/34846584/whats-the-recommended-way-to-import-unittest-or-unittest2-depending-on-pyth/66616071
# try:
#    import unittest2 as unittest
# except ImportError:
#    import unittest

# check for --test_pip arg
parser = argparse.ArgumentParser()
parser.add_argument(
    "--test_pip", help="to test package installed with pip", action="store_true"
)
parser.add_argument(
    "--offline",
    help="skip the tests that download from the internet",
    action="store_true",
)
args = parser.parse_args()

if not args.test_pip:
    # add module folder to import paths for testing local src
    sys.path.append(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    )
    # reverse the order so we make sure to get the local src module
    sys.path.reverse()

from bigfix_prefetch import *
from bigfix_prefetch.prefetch_validate import (  # pylint: disable=import-error
    validate_prefetch,
)

# print(prefetch_validate.__file__)

# make sure we are testing the right place:
if args.test_pip:
    # this will false positive on windows
    assert "/src/bigfix_prefetch/prefetch_validate.py" not in prefetch_validate.__file__
else:
    # check for only 'src' so it will work on windows and non-windows
    assert "src" in prefetch_validate.__file__

# pylint: disable=line-too-long

EXAMPLES_BAD = [
    # 0 size is wrong
    "add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=0 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    # size must be an integer
    "add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=ABC url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    # size must be a positive integer
    "add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=-1 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    # sha1 must be 40 characters
    "add prefetch item name=unzip.exe sha1=8d9b5190aace52a size=55 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    # sha256 must be 64 characters
    "add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157 size=55 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    # sha1 must be 40 characters
    "add prefetch item name=unzip.exe sha1=4cbd040533a2f43f sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=55 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    # sha256 must be 64 characters
    {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": "e1652b058195db3f5f754b7ab430652ae04a50b8",
        "file_sha256": "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4aQQ",
        "download_url": "http://software.bigfix.com/download/redist/unzip-5.52.exe",
    },
]

EXAMPLES_GOOD = [
    {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": "e1652b058195db3f5f754b7ab430652ae04a50b8",
        "file_sha256": "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a",
        "download_url": "http://software.bigfix.com/download/redist/unzip-5.52.exe",
    },
    "add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=167936 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    "add prefetch item name=unzip.exe sha1=e1652b058195db3f5f754b7ab430652ae04a50b8 size=167936 url=http://software.bigfix.com/download/redist/unzip-5.52.exe",
    "prefetch unzip.exe sha1:e1652b058195db3f5f754b7ab430652ae04a50b8 size:167936 http://software.bigfix.com/download/redist/unzip-5.52.exe",
    "prefetch file.txt sha1:4cbd040533a2f43fc6691d773d510cda70f4126a size:5 http://unknown sha256:41af286dc0b172ed2f1ca934fd2278de4a1192302ffa07087cea2682e7d372e3",
    # for some reason this is bad on ubuntu when the module is installed with pip? need to investigate.
    "prefetch google.com sha1:f5c694d8dc2804e1fa61515a40b4088e5cd0b91c size:13794 http://google.com/google.com sha256:6378c533fa5224f21b177e72f172a949a5b16c6aad9be625435a0a797c0d31b0",
]

tests_count = 0  # pylint: disable=invalid-name


for i in EXAMPLES_GOOD:
    # print(i)
    tests_count += 1
    assert prefetch_validate.validate_prefetch(i) is True
    tests_count += 1
    assert prefetches_have_matching_hashes.prefetches_have_matching_hashes(i, i) is True
    tests_count += 1
    assert validate_prefetch(i) is True

for i in EXAMPLES_BAD:
    tests_count += 1
    # print(i)
    assert prefetch_validate.validate_prefetch(i) is False

# test 2 equivalent:
tests_count += 1
assert (
    prefetches_have_matching_hashes.prefetches_have_matching_hashes(
        EXAMPLES_GOOD[0], EXAMPLES_GOOD[1]
    )
    is True
)
tests_count += 1
assert (
    prefetches_have_matching_hashes.prefetches_have_matching_hashes(
        EXAMPLES_GOOD[0], EXAMPLES_GOOD[2]
    )
    is True
)

# test bad comparison due to no matching hashes:
tests_count += 1
assert (
    prefetches_have_matching_hashes.prefetches_have_matching_hashes(
        EXAMPLES_GOOD[1], EXAMPLES_GOOD[2]
    )
    is False
)


# pylint: disable=line-too-long

# test against known output
tests_count += 1
assert (
    prefetch_from_dictionary.prefetch_from_dictionary(EXAMPLES_GOOD[0])
    == "prefetch unzip.exe sha1:e1652b058195db3f5f754b7ab430652ae04a50b8 size:167936 http://software.bigfix.com/download/redist/unzip-5.52.exe sha256:8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
)

# test against known output
tests_count += 1
assert (
    prefetch_from_dictionary.prefetch_from_dictionary(EXAMPLES_GOOD[0], "block")
    == "add prefetch item name=unzip.exe sha1=e1652b058195db3f5f754b7ab430652ae04a50b8 size=167936 url=http://software.bigfix.com/download/redist/unzip-5.52.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
)

# test against known output
tests_count += 1
assert "prefetch tests.py " in prefetch_from_file.file_to_prefetch(
    os.path.abspath(__file__)
)

# --- issue #18: hashes must be hexadecimal, not only the right length ---
EXAMPLES_BAD_HEX = [
    "prefetch a.exe sha1:"
    + "z" * 40
    + " size:10 https://x.com/a.exe sha256:"
    + "a" * 64,
    "prefetch a.exe sha1:"
    + "a" * 40
    + " size:10 https://x.com/a.exe sha256:"
    + "g" * 64,
    "add prefetch item name=a.exe sha1="
    + "z" * 40
    + " size=10 url=https://x.com/a.exe sha256="
    + "a" * 64,
    "add prefetch item name=a.exe sha256=" + "g" * 64 + " size=10 url=https://x.com/a",
    {
        "file_name": "a.exe",
        "file_size": "10",
        "file_sha1": "_" * 40,
        "download_url": "https://x.com/a.exe",
    },
]
for i in EXAMPLES_BAD_HEX:
    tests_count += 1
    assert prefetch_validate.validate_prefetch(i) is False, i

# mixed case hex is still valid:
tests_count += 1
assert (
    prefetch_validate.validate_prefetch(
        "prefetch a.exe sha1:"
        + "aB0" * 13
        + "c size:10 https://x.com/a.exe sha256:"
        + "Ff9" * 21
        + "e"
    )
    is True
)


# --- issue #21: offline download tests (local server / patched urlopen) ---
# pylint: disable=wrong-import-order,ungrouped-imports
import contextlib  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import socket  # noqa: E402
import ssl  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402
from unittest import mock  # noqa: E402

KNOWN_BYTES = b"hello"
BIG_BYTES = b"x" * (1024 * 1024)


class _Handler(BaseHTTPRequestHandler):
    """serve fixed bytes for offline tests"""

    def do_GET(self):  # pylint: disable=invalid-name
        """GET handler"""
        body = BIG_BYTES if self.path.startswith("/big") else KNOWN_BYTES
        self.send_response(200)
        if not self.path.startswith("/nolength"):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_args):  # pylint: disable=arguments-differ
        """silence the server log"""


httpd = HTTPServer(("127.0.0.1", 0), _Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE_URL = "http://127.0.0.1:%d" % httpd.server_address[1]

KNOWN_PREFETCH = {
    "file_name": "a.exe",
    "file_size": str(len(KNOWN_BYTES)),
    "file_sha1": hashlib.sha1(KNOWN_BYTES).hexdigest(),
    "file_sha256": hashlib.sha256(KNOWN_BYTES).hexdigest(),
    "download_url": BASE_URL + "/a.exe",
}  # type: dict

# regression: url_to_prefetch returns the same values as before
tests_count += 1
result_dict = prefetch_from_url.url_to_prefetch(BASE_URL + "/a.exe?x=1", True)
assert result_dict["file_name"] == "a.exe", result_dict
assert result_dict["file_size"] == len(KNOWN_BYTES)
assert result_dict["file_sha1"] == hashlib.sha1(KNOWN_BYTES).hexdigest()
assert result_dict["file_sha256"] == hashlib.sha256(KNOWN_BYTES).hexdigest()
assert result_dict["file_md5"] == hashlib.md5(KNOWN_BYTES).hexdigest()
assert result_dict["download_url"] == BASE_URL + "/a.exe?x=1"

# regression: prefetch() returns the regenerated dict on match, None on mismatch
tests_count += 1
assert prefetch.prefetch(dict(KNOWN_PREFETCH), False)["file_sha256"] == (
    KNOWN_PREFETCH["file_sha256"]
)
tests_count += 1
bad_hash = dict(KNOWN_PREFETCH, file_sha1="0" * 40, file_sha256="0" * 64)
assert prefetch.prefetch(bad_hash, False) is None
tests_count += 1
bad_size = dict(KNOWN_PREFETCH, file_size="6")
assert prefetch.prefetch(bad_size, False) is None

# hashes compare case-insensitively
tests_count += 1
upper = dict(KNOWN_PREFETCH)  # type: dict
upper["file_sha1"] = upper["file_sha1"].upper()
upper["file_sha256"] = upper["file_sha256"].upper()
assert prefetch.prefetch(upper, False) is not None

# regression: add_sha256_prefetch keeps the input's spelling
tests_count += 1
statement_in = "prefetch a.exe sha1:%s size:5 %s/a.exe" % (
    KNOWN_PREFETCH["file_sha1"],
    BASE_URL,
)
statement_out = prefetch.add_sha256_prefetch(statement_in)
assert statement_out.startswith("prefetch a.exe "), statement_out
assert "sha256:" + KNOWN_PREFETCH["file_sha256"] in statement_out
tests_count += 1
block_in = "add prefetch item name=a.exe sha1=%s size=5 url=%s/a.exe" % (
    KNOWN_PREFETCH["file_sha1"],
    BASE_URL,
)
block_out = prefetch.add_sha256_prefetch(block_in)
assert block_out.startswith("add prefetch item name=a.exe "), block_out
assert "sha256=" + KNOWN_PREFETCH["file_sha256"] in block_out


class _FakeResponse:
    """fake urlopen response that counts the bytes it returns"""

    def __init__(self, body) -> None:
        self._body = io.BytesIO(body)
        self.bytes_returned = 0
        self.headers = {}  # type: dict

    def read(self, amount=-1):
        """read like a socket file"""
        data = self._body.read(amount)
        self.bytes_returned += len(data)
        return data

    def close(self):
        """close"""

    def info(self):
        """headers"""
        return self.headers


class _RecordingOpener:  # pylint: disable=too-few-public-methods
    """stand-in for urlopen that records how it was called"""

    def __init__(self, body=KNOWN_BYTES) -> None:
        self.body = body
        self.calls = []  # type: list
        self.responses = []  # type: list

    def __call__(self, url, *call_args, **kwargs):
        self.calls.append((url, call_args, kwargs))
        response = _FakeResponse(self.body)
        self.responses.append(response)
        return response


# 1. TLS verification is on by default
tests_count += 1
opener = _RecordingOpener()
with mock.patch.object(prefetch_from_url, "urlopen", opener):
    prefetch_from_url.url_to_prefetch("https://example.invalid/a.exe", True)
ctx = opener.calls[0][2]["context"]
assert ctx.verify_mode == ssl.CERT_REQUIRED, ctx.verify_mode
assert ctx.check_hostname is True

# ... and verify_tls=False is an explicit opt-out
tests_count += 1
opener = _RecordingOpener()
with mock.patch.object(prefetch_from_url, "urlopen", opener):
    prefetch_from_url.url_to_prefetch(
        "https://example.invalid/a.exe", True, verify_tls=False
    )
ctx = opener.calls[0][2]["context"]
assert ctx.verify_mode == ssl.CERT_NONE
assert ctx.check_hostname is False

# prefetch() and add_sha256_prefetch() pass verify_tls through, default on
tests_count += 1
opener = _RecordingOpener()
https_prefetch = dict(KNOWN_PREFETCH, download_url="https://example.invalid/a.exe")
with mock.patch.object(prefetch_from_url, "urlopen", opener):
    assert prefetch.prefetch(dict(https_prefetch), False) is not None
    assert prefetch.prefetch(dict(https_prefetch), False, verify_tls=False)
    assert "sha256" in prefetch.add_sha256_prefetch(
        dict(https_prefetch), verify_tls=False
    )
assert opener.calls[0][2]["context"].verify_mode == ssl.CERT_REQUIRED
assert opener.calls[1][2]["context"].verify_mode == ssl.CERT_NONE
assert opener.calls[2][2]["context"].verify_mode == ssl.CERT_NONE

# 2. a timeout is always passed, default and explicit
tests_count += 1
assert opener.calls[0][2]["timeout"] == prefetch_from_url.DEFAULT_TIMEOUT
assert prefetch_from_url.DEFAULT_TIMEOUT > 0
tests_count += 1
stall = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
stall.bind(("127.0.0.1", 0))
stall.listen(5)  # never accept, never respond
STALL_URL = "http://127.0.0.1:%d/a.exe" % stall.getsockname()[1]
start = time.time()
try:
    prefetch_from_url.url_to_prefetch(STALL_URL, True, timeout=1)
    raise AssertionError("stalled download did not time out")
except (socket.timeout, OSError):
    pass
assert time.time() - start < 10
stall.close()

# 3. size cap: stop reading after size + 1 bytes and fail verification
tests_count += 1
opener = _RecordingOpener(BIG_BYTES)
with mock.patch.object(prefetch_from_url, "urlopen", opener):
    assert prefetch.prefetch(dict(KNOWN_PREFETCH), False) is None
assert opener.responses[0].bytes_returned <= len(KNOWN_BYTES) + 1, opener.responses[
    0
].bytes_returned

# url_to_prefetch has a configurable cap when no size is known
tests_count += 1
opener = _RecordingOpener(BIG_BYTES)
with mock.patch.object(prefetch_from_url, "urlopen", opener):
    try:
        prefetch_from_url.url_to_prefetch("http://x.invalid/a", True, max_size=100)
        raise AssertionError("size cap not enforced")
    except prefetch_from_url.DownloadTooLargeError:
        pass
assert opener.responses[0].bytes_returned <= 101
tests_count += 1
assert prefetch_from_url.DEFAULT_MAX_SIZE > 0

# a real server sending more than declared is also stopped
tests_count += 1
assert (
    prefetch.prefetch(dict(KNOWN_PREFETCH, download_url=BASE_URL + "/big"), False)
    is None
)
tests_count += 1
assert (
    prefetch.prefetch(dict(KNOWN_PREFETCH, download_url=BASE_URL + "/nolength"), False)
    is not None
)

# 4. nothing printed to stdout on success or mismatch
tests_count += 1
captured = io.StringIO()
captured_err = io.StringIO()
with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured_err):
    prefetch.prefetch(dict(KNOWN_PREFETCH), False)
    prefetch.prefetch(dict(bad_hash), False)
    prefetch.prefetch(dict(KNOWN_PREFETCH, download_url=BASE_URL + "/big"), False)
    prefetch.add_sha256_prefetch(statement_in)
assert captured.getvalue() == "", captured.getvalue()
# no logging output either unless the application configures a handler
for log_text in ("do not match", "larger than"):
    assert log_text not in captured_err.getvalue(), captured_err.getvalue()

# 5. the given name is kept; the URL basename is the fallback
tests_count += 1
named = prefetch.add_sha256_prefetch(
    "prefetch myname.exe sha1:%s size:5 %s/other.exe"
    % (KNOWN_PREFETCH["file_sha1"], BASE_URL)
)
assert named.startswith("prefetch myname.exe "), named
tests_count += 1
unnamed = dict(KNOWN_PREFETCH)  # type: dict
unnamed["download_url"] = BASE_URL + "/other.exe?q=1"
del unnamed["file_name"]
assert prefetch.prefetch(unnamed, False)["file_name"] == "other.exe"

httpd.shutdown()

if args.offline:
    print("-------------------------------------")
    print("Success: %d Tests pass (offline)" % tests_count)
    sys.exit(0)

# test against known output
# NOTE: This is will actually get the file from the internet, which could be slow or fail for transient network reasons
tests_count += 1
# validate file_sha256 is in the returned python dictionary result:
assert "file_sha256" in prefetch.prefetch(EXAMPLES_GOOD[0], False)

# test against known output
# NOTE: This is will actually get the file from the internet, which could be slow or fail for transient network reasons
tests_count += 1
# validate file_sha256 is in the returned python dictionary result:
assert "sha256" in prefetch.add_sha256_prefetch(EXAMPLES_GOOD[3], False)

# tests pass, return 0:
print("-------------------------------------")

print("Success: %d Tests pass" % tests_count)
print("")
sys.exit(0)
