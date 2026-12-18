#!/usr/bin/env python
"""This script takes a bigfix prefetch and downloads the file

The downloaded file will be validated against the prefetch statement

This validates both the prefetch and the resulting file downloaded are still valid

Validation Steps: Size, SHA1, SHA256, SHA512 (each one the prefetch has;
warn if sha256 is not present, but generate it, and generate sha512 too)

This script accepts a prefetch statement, or prefetch block, or a dictionary with prefetch info
"""
# Related:
#  - https://github.com/jgstew/tools/blob/master/Python/url_to_prefetch.py

import logging
import os.path
import site
import typing
import warnings

# add the module path
site.addsitedir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bigfix_prefetch.prefetch_from_url  # pylint: disable=import-error,wrong-import-position
import bigfix_prefetch.prefetch_parse  # pylint: disable=import-error,wrong-import-position
import bigfix_prefetch.prefetch_validate  # pylint: disable=import-error,wrong-import-position
import bigfix_prefetch.prefetches_have_matching_hashes  # pylint: disable=import-error,wrong-import-position

LOGGER = logging.getLogger(__name__)
DEFAULT_TIMEOUT = bigfix_prefetch.prefetch_from_url.DEFAULT_TIMEOUT


# pylint: disable=too-many-arguments,too-many-positional-arguments
def add_sha256_prefetch(
    prefetch_to_update,
    save_file=False,
    verify_tls=False,
    timeout=DEFAULT_TIMEOUT,
    include_sha512=True,
):
    """This function will update a prefetch to add sha256, and sha512 too

    The download is checked against the prefetch's size and every hash it has,
    so TLS verification is off by default here, as before; pass verify_tls=True
    to also require a trusted certificate. include_sha512=False adds only
    sha256 (a sha512 the prefetch already has is kept).

    Raises ValueError if the download does not match the prefetch.
    """
    return _add_hashes(
        prefetch_to_update, save_file, verify_tls, timeout, include_sha512, "sha256"
    )


def add_sha512_prefetch(
    prefetch_to_update, save_file=False, verify_tls=False, timeout=DEFAULT_TIMEOUT
):
    """This function will update a prefetch to add sha512 (and sha256 if missing)

    BigFix 10.x and later clients accept sha512. Like add_sha256_prefetch(),
    the download is checked against the prefetch's size and every hash it has.

    Raises ValueError if the download does not match the prefetch.
    """
    return _add_hashes(
        prefetch_to_update, save_file, verify_tls, timeout, True, "sha512"
    )


def _add_hashes(
    prefetch_to_update, save_file, verify_tls, timeout, include_sha512, added
):
    """download and check the prefetch, then return it with the hashes added"""

    # get prefetch type: (block or statement)
    if isinstance(prefetch_to_update, dict):
        prefetch_type = prefetch_to_update.get("prefetch_type", "statement")
    else:
        parsed = bigfix_prefetch.prefetch_parse.parse_prefetch(prefetch_to_update)
        prefetch_type = parsed["prefetch_type"]

    # get updated prefetch: (the False means the file will not be saved to disk)
    updated_prefetch = prefetch(
        prefetch_to_update, save_file, verify_tls, timeout, include_sha512
    )
    if updated_prefetch is None:
        raise ValueError(
            "the download does not match the prefetch, %s not added: %s"
            % (added, prefetch_to_update)
        )

    updated_prefetch["prefetch_type"] = prefetch_type

    return bigfix_prefetch.prefetch_from_dictionary.prefetch_from_dictionary(
        updated_prefetch
    )


def prefetch(
    prefetch_data: typing.Union[str, dict],
    save_file=True,
    verify_tls=False,
    timeout=DEFAULT_TIMEOUT,
    include_sha512=True,
):
    """actually prefetch the file and validate the file and prefetch data

    Returns the regenerated prefetch dictionary if the download matches, else None.
    It has file_sha512 unless include_sha512 is False and the prefetch had none;
    a sha512 the prefetch has is always checked.
    The download stops once it is larger than the prefetch's size.
    The download is checked against the prefetch's size and hashes, so TLS
    verification is off by default here, as before; verify_tls=True turns it on.
    """
    parsed_prefetch = {}
    file_path = None

    # make sure prefetch is valid first
    if not bigfix_prefetch.prefetch_validate.validate_prefetch(prefetch_data):
        warnings.warn("ERROR: bad prefetch")
        raise AttributeError

    if isinstance(prefetch_data, dict):
        parsed_prefetch = prefetch_data
    else:
        parsed_prefetch = bigfix_prefetch.prefetch_parse.parse_prefetch(prefetch_data)

    # keep the given name; fall back on the url's file name
    file_name = parsed_prefetch.get(
        "file_name"
    ) or bigfix_prefetch.prefetch_from_url.filename_from_url(
        parsed_prefetch["download_url"]
    )

    # if file_path doesn't exist, then use file_name and current directory
    #  if file doesn't exist, then download file there
    #  then validate it against prefetch data

    if save_file:
        if "file_path" in parsed_prefetch:
            file_path = parsed_prefetch["file_path"]
        else:
            file_path = file_name
        LOGGER.debug("saving download to %s", file_path)

    # regenerate the prefetch, then compare.
    # read at most size + 1 bytes so a wrong or hostile url cannot send more
    try:
        test_prefetch = bigfix_prefetch.prefetch_from_url.url_to_prefetch(
            parsed_prefetch["download_url"],
            True,
            file_path,
            verify_tls=verify_tls,
            timeout=timeout,
            max_size=int(parsed_prefetch["file_size"]),
        )
    except bigfix_prefetch.prefetch_from_url.DownloadTooLargeError as err:
        LOGGER.error("prefetch does not match: %s", err)
        return None

    if not include_sha512 and "file_sha512" not in parsed_prefetch:
        test_prefetch.pop("file_sha512", None)

    LOGGER.debug("downloaded: %s", test_prefetch)
    LOGGER.debug("expected: %s", parsed_prefetch)

    # get boolean result of if prefetches match:
    result = (
        bigfix_prefetch.prefetches_have_matching_hashes.prefetches_have_matching_hashes(
            parsed_prefetch, test_prefetch
        )
    )

    if result:
        LOGGER.debug("prefetches match")
        test_prefetch["file_name"] = file_name
        return test_prefetch

    LOGGER.error(
        "prefetches do not match! either the prefetch or the download is invalid!"
    )
    return None


def main():
    """Only called if prefetch is run directly"""
    prefetch_test = {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": "e1652b058195db3f5f754b7ab430652ae04a50b8",
        "download_url": "http://software.bigfix.com/download/redist/unzip-5.52.exe",
    }
    prefetch_result = prefetch(prefetch_test, False)
    print(prefetch_result)
    return prefetch_result


# if called directly, then run this example:
if __name__ == "__main__":
    main()
