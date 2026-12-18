#!/usr/bin/env python
"""
function url_to_prefetch(url) takes
    Input a URL of a file
        downloads the file at the URL, and
    Outputs a BigFix Prefetch statement.
"""
# NOTE: Consider adding options to cache the file downloads & log/cache the prefetches generated

import logging
import os.path
import posixpath
import ssl
import sys
from hashlib import md5, sha1, sha256, sha512

try:  # Python 3
    from urllib.parse import urlparse
    from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener
except ImportError:  # Python 2
    from urllib2 import (  # type: ignore[no-redef]
        HTTPRedirectHandler,
        HTTPSHandler,
        build_opener,
    )
    from urlparse import urlparse  # type: ignore[no-redef]

import site

# add the module path
site.addsitedir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# pylint: disable=wrong-import-position
from bigfix_prefetch.prefetch_from_dictionary import prefetch_from_dictionary

LOGGER = logging.getLogger(__name__)

# seconds to wait on the connection or between reads before giving up
DEFAULT_TIMEOUT = 60
# largest download accepted when the caller does not give a size (10 GiB)
DEFAULT_MAX_SIZE = 10 * 1024 * 1024 * 1024


class DownloadTooLargeError(ValueError):
    """raised when a download is larger than the size allowed"""


class InsecureRedirectError(ValueError):
    """raised when an https download redirects to a url that is not https"""


class NoDowngradeRedirectHandler(HTTPRedirectHandler):
    """follow redirects, but never from https to a url that is not https

    urllib follows https -> http redirects, which would skip the TLS check for
    the hop that serves the file. Used only while TLS is verified.
    """

    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """refuse a downgrade, else redirect as urllib normally does"""
        old_scheme = urlparse(req.get_full_url()).scheme
        new_scheme = urlparse(newurl).scheme
        if old_scheme == "https" and new_scheme != "https":
            if fp is not None:
                fp.close()
            raise InsecureRedirectError(
                "refusing redirect from https to %s: %s -> %s"
                % (new_scheme or "a relative url", req.get_full_url(), newurl)
            )
        return HTTPRedirectHandler.redirect_request(
            self, req, fp, code, msg, headers, newurl
        )


def open_url(url, context, timeout):
    """open url with the given SSL context and timeout

    When the context verifies certificates, redirects from https to http are
    refused (InsecureRedirectError).
    """
    handlers = [HTTPSHandler(context=context)]
    if context.verify_mode != ssl.CERT_NONE:
        handlers.append(NoDowngradeRedirectHandler())
    return build_opener(*handlers).open(url, timeout=timeout)


def main():
    """Only called if this script is run directly"""
    if len(sys.argv) == 2:
        print(url_to_prefetch(sys.argv[1]))
    else:
        example_url = "http://software.bigfix.com/download/redist/unzip-5.52.exe"
        print(url_to_prefetch(example_url, True))  # pylint: disable=line-too-long
        print(url_to_prefetch(example_url))  # pylint: disable=line-too-long
        print(prefetch_from_dictionary(url_to_prefetch(example_url, True), "block"))


def filename_from_url(url):
    """file name for a url: its basename without any ?query string"""
    filename = posixpath.basename(url)
    # handle case where the url has ? then parameters after the filename
    index = filename.find("?")
    if index != -1:
        filename = filename[:index]
    return filename


def ssl_context(verify_tls=True):
    """SSL context for downloads: verifies certificates unless verify_tls is False"""
    ctx = ssl.create_default_context()
    if verify_tls:
        try:
            # add certifi's CA bundle when installed, for pythons with no CA store
            import certifi  # pylint: disable=import-outside-toplevel

            ctx.load_verify_locations(certifi.where())
        except (ImportError, IOError, OSError):
            pass
    else:
        # explicit opt-out: the download is no better authenticated than http
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _content_length(response):
    """Content-Length of a response as an int, or None"""
    try:
        return int(response.info().get("Content-Length"))
    except (AttributeError, TypeError, ValueError):
        return None


def _read_response(response, max_size, url, hashes, file_save=None):
    """read the response in chunks into the hashes (and file_save if given)

    Reads at most max_size + 1 bytes and raises DownloadTooLargeError once more
    than max_size bytes arrive. Returns the number of bytes read.
    """
    # chunksize seems like it could be anything
    #   it is probably best if it is a multiple of a typical hash block_size
    #   a larger chunksize is probably best for faster downloads
    chunksize = max(384000, max(a_hash.block_size for a_hash in hashes))
    size = 0
    while True:
        # never read more than max_size + 1 bytes in total
        chunk = response.read(min(chunksize, max_size + 1 - size))
        if not chunk:
            break
        # get size of chunk and add to existing size
        size += len(chunk)
        if size > max_size:
            raise DownloadTooLargeError(
                "download is larger than the %d bytes allowed: %s" % (max_size, url)
            )
        # add chunk to hash computations
        for a_hash in hashes:
            a_hash.update(chunk)
        # save file if handler
        if file_save:
            file_save.write(chunk)
    return size


def _prefetch_dictionary(filename, size, hashes, url, include_sha512):
    """the prefetch dictionary for a download; hashes are sha1, sha256, md5, sha512"""
    prefetch_dictionary = {
        "file_name": filename,
        "file_size": size,
        "file_sha1": hashes[0].hexdigest(),
        "file_sha256": hashes[1].hexdigest(),
        "file_md5": hashes[2].hexdigest(),
    }
    if include_sha512:
        prefetch_dictionary["file_sha512"] = hashes[3].hexdigest()
    prefetch_dictionary["download_url"] = url
    return prefetch_dictionary


# pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
def url_to_prefetch(
    url,
    bool_return_dictionary=False,
    file_save_path=None,
    verify_tls=True,
    timeout=DEFAULT_TIMEOUT,
    max_size=None,
    include_sha512=True,
):
    """stream down file from url and calculate size & hashes, output BigFix prefetch

    verify_tls: check the server's TLS certificate and host name (default True),
        and refuse redirects from https to http (InsecureRedirectError).
    timeout: seconds to wait to connect and for each read (default 60).
    max_size: stop and raise DownloadTooLargeError once more than this many
        bytes arrive (default DEFAULT_MAX_SIZE). At most max_size + 1 are read.
    include_sha512: add file_sha512, so the prefetch has a sha512 (default
        True). 10.x and 11.x clients accept it; pass False to leave it out.
    """
    if max_size is None:
        max_size = DEFAULT_MAX_SIZE
    hashes = sha1(), sha256(), md5(), sha512()
    size = 0

    filename = filename_from_url(url)
    file_save = None

    if file_save_path:
        # check if file already exists
        if not os.path.exists(file_save_path):
            # pylint: disable=consider-using-with
            file_save = open(file_save_path, "wb")
            # pylint: enable=consider-using-with
        else:
            # consider deleting the file?
            LOGGER.warning("file already exists, not saving: %s", file_save_path)

    response = None
    try:
        # start download process:
        response = open_url(url, context=ssl_context(verify_tls), timeout=timeout)

        content_length = _content_length(response)
        if content_length is not None and content_length > max_size:
            raise DownloadTooLargeError(
                "Content-Length %d is larger than the %d bytes allowed: %s"
                % (content_length, max_size, url)
            )

        size = _read_response(response, max_size, url, hashes, file_save)
    except BaseException:
        # do not leave a partial download behind
        if file_save:
            file_save.close()
            file_save = None
            try:
                os.remove(file_save_path)
            except OSError:
                pass
        raise
    finally:
        if response is not None:
            response.close()
        # close file handler if used
        if file_save:
            file_save.close()

    prefetch_dictionary = _prefetch_dictionary(
        filename, size, hashes, url, include_sha512
    )

    if bool_return_dictionary:
        return prefetch_dictionary
    return prefetch_from_dictionary(prefetch_dictionary)


# if called directly, then run this example:
if __name__ == "__main__":
    main()

# References:
# https://stackoverflow.com/questions/1517616/stream-large-binary-files-with-urllib2-to-file
# https://gist.github.com/Zireael-N/ed36997fd1a967d78cb2

#  AWS Lambda
# from url_to_prefetch import url_to_prefetch
# def lambda_handler(event, context):
#    print( event['url_to_prefetch'] )
#    return url_to_prefetch( event['url_to_prefetch'] )
