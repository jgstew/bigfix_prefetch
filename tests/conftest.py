"""shared pytest setup and fixtures for bigfix_prefetch

Run against the local source (default):   python -m pytest
Run against the installed package:        python -m pytest --test-pip
Also run the tests that use the internet: python -m pytest --network
"""

import hashlib
import io
import os
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

SRC_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"
)


def pytest_addoption(parser):
    """command line options for this test suite"""
    parser.addoption(
        "--test-pip",
        "--test_pip",
        action="store_true",
        default=False,
        help="test the bigfix_prefetch package installed with pip, not ./src",
    )
    parser.addoption(
        "--network",
        action="store_true",
        default=False,
        help="also run the tests that download from the internet",
    )


def pytest_configure(config):
    """put ./src first on the import path unless testing the installed package"""
    config.addinivalue_line(
        "markers", "network: downloads from the internet (needs --network)"
    )
    if not config.getoption("--test-pip"):
        sys.path.insert(0, SRC_DIR)


def pytest_collection_modifyitems(config, items):
    """skip internet tests unless --network is given"""
    if config.getoption("--network"):
        return
    skip = pytest.mark.skip(reason="needs --network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def test_pip(request):
    """True when testing the installed package"""
    return request.config.getoption("--test-pip")


# --- known file content and its prefetch values ---

KNOWN_BYTES = b"hello"


def prefetch_dict_for(body, url, name="a.exe"):
    """the prefetch dictionary that matches body served at url"""
    return {
        "file_name": name,
        "file_size": str(len(body)),
        "file_sha1": hashlib.sha1(body).hexdigest(),
        "file_sha256": hashlib.sha256(body).hexdigest(),
        "download_url": url,
    }


# --- local HTTP server on 127.0.0.1 ---


class _Server(HTTPServer):
    """HTTPServer that holds the routes it serves and the paths requested"""

    routes = {}  # type: dict
    requests = []  # type: list


class _Handler(BaseHTTPRequestHandler):
    """serve the bytes registered for a path in server.routes"""

    def do_GET(self):  # pylint: disable=invalid-name
        """GET handler"""
        self.server.requests.append(self.path)
        path = self.path.split("?")[0]
        if path not in self.server.routes:
            self.send_error(404)
            return
        body, send_length = self.server.routes[path]
        self.send_response(200)
        if send_length:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the client stopped reading early, which some tests expect

    def log_message(self, *_args):  # pylint: disable=arguments-differ
        """silence the server log"""


class LocalServer:
    """a local HTTP server; add files with serve()"""

    def __init__(self) -> None:
        self.httpd = _Server(("127.0.0.1", 0), _Handler)
        self.httpd.routes = {}
        self.httpd.requests = []
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()
        self.base_url = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def serve(self, path, body, send_length=True):
        """serve body at path; returns its full URL"""
        self.httpd.routes[path] = (body, send_length)
        return self.base_url + path

    @property
    def requests(self):
        """paths requested so far"""
        return self.httpd.requests

    def close(self):
        """stop the server"""
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server():
    """a fresh local HTTP server for each test"""
    local_server = LocalServer()
    yield local_server
    local_server.close()


@pytest.fixture
def stall_url():
    """a URL whose server accepts the connection but never answers"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)  # never accept(), never respond
    yield "http://127.0.0.1:%d/a.exe" % sock.getsockname()[1]
    sock.close()


# --- stand-in for urlopen ---


class FakeResponse:
    """urlopen response stand-in that counts the bytes it hands out"""

    def __init__(self, body, headers=None) -> None:
        self._body = io.BytesIO(body)
        self.bytes_returned = 0
        self.read_sizes = []  # type: list
        self.closed = False
        self.headers = headers or {}

    def read(self, amount=-1):
        """read like a socket file"""
        self.read_sizes.append(amount)
        data = self._body.read(amount)
        self.bytes_returned += len(data)
        return data

    def close(self):
        """close"""
        self.closed = True

    def info(self):
        """headers"""
        return self.headers


class FakeOpener:
    """urlopen stand-in that records every call"""

    def __init__(self, body=KNOWN_BYTES, headers=None, error=None) -> None:
        self.body = body
        self.headers = headers
        self.error = error
        self.calls = []  # type: list
        self.responses = []  # type: list

    def __call__(self, url, *args, **kwargs):
        self.calls.append({"url": url, "args": args, "kwargs": kwargs})
        if self.error is not None:
            raise self.error
        response = FakeResponse(self.body, self.headers)
        self.responses.append(response)
        return response

    @property
    def context(self):
        """SSL context passed on the last call"""
        return self.calls[-1]["kwargs"]["context"]

    @property
    def timeout(self):
        """timeout passed on the last call"""
        return self.calls[-1]["kwargs"]["timeout"]


@pytest.fixture
def fake_urlopen(monkeypatch):
    """replace urlopen in prefetch_from_url; call it with a body to set one"""
    from bigfix_prefetch import (  # pylint: disable=import-outside-toplevel
        prefetch_from_url,
    )

    def install(body=KNOWN_BYTES, headers=None, error=None):
        opener = FakeOpener(body, headers, error)
        monkeypatch.setattr(prefetch_from_url, "urlopen", opener)
        return opener

    return install
