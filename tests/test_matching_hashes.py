"""tests for prefetches_have_matching_hashes"""

import pytest

from bigfix_prefetch import prefetches_have_matching_hashes as matching
from bigfix_prefetch.prefetches_have_matching_hashes import (
    prefetches_have_matching_hashes,
)

SHA1 = "e1652b058195db3f5f754b7ab430652ae04a50b8"
SHA256 = "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a"
URL = "http://software.bigfix.com/download/redist/unzip-5.52.exe"
BOTH = {
    "file_name": "unzip.exe",
    "file_size": "167936",
    "file_sha1": SHA1,
    "file_sha256": SHA256,
    "download_url": URL,
}
SHA256_ONLY_BLOCK = "add prefetch item name=unzip.exe sha256=%s size=167936 url=%s" % (
    SHA256,
    URL,
)
SHA1_ONLY_BLOCK = "add prefetch item name=unzip.exe sha1=%s size=167936 url=%s" % (
    SHA1,
    URL,
)
SHA1_ONLY_STATEMENT = "prefetch unzip.exe sha1:%s size:167936 %s" % (SHA1, URL)


def _other(**changes):
    return dict(BOTH, **changes)


def test_identical_match():
    """a prefetch matches itself"""
    assert prefetches_have_matching_hashes(dict(BOTH), dict(BOTH)) is True


@pytest.mark.parametrize(
    "other", [SHA256_ONLY_BLOCK, SHA1_ONLY_BLOCK, SHA1_ONLY_STATEMENT]
)
def test_dict_matches_equivalent_string(other):
    """a dict matches a string with the same size and a common hash"""
    assert prefetches_have_matching_hashes(dict(BOTH), other) is True
    assert prefetches_have_matching_hashes(other, dict(BOTH)) is True


def test_no_common_hash_does_not_match():
    """sha1-only vs sha256-only shares no hash to compare, so no match"""
    assert prefetches_have_matching_hashes(SHA256_ONLY_BLOCK, SHA1_ONLY_BLOCK) is False


def test_size_mismatch():
    """different sizes do not match even when hashes agree"""
    with pytest.warns(UserWarning, match="file_size does not match"):
        assert (
            prefetches_have_matching_hashes(BOTH, _other(file_size="167937")) is False
        )


def test_sha256_mismatch():
    """a different sha256 does not match even when sha1 agrees"""
    with pytest.warns(UserWarning, match="file_sha256 does not match"):
        assert (
            prefetches_have_matching_hashes(BOTH, _other(file_sha256="0" * 64)) is False
        )


def test_sha1_mismatch():
    """a different sha1 does not match even when sha256 agrees"""
    with pytest.warns(UserWarning, match="SHA1 does not match"):
        assert (
            prefetches_have_matching_hashes(BOTH, _other(file_sha1="0" * 40)) is False
        )


def test_hashes_compare_case_insensitively():
    """the same hash in upper case still matches"""
    upper = _other(file_sha1=SHA1.upper(), file_sha256=SHA256.upper())
    assert prefetches_have_matching_hashes(BOTH, upper) is True


def test_sha256_required():
    """sha256_required=True needs sha256 in both"""
    assert prefetches_have_matching_hashes(BOTH, SHA1_ONLY_STATEMENT) is True
    with pytest.warns(UserWarning):
        assert prefetches_have_matching_hashes(BOTH, SHA1_ONLY_STATEMENT, True) is False
    assert prefetches_have_matching_hashes(BOTH, dict(BOTH), True) is True


def test_invalid_prefetch_does_not_match():
    """an invalid prefetch never matches"""
    with pytest.warns(UserWarning, match="one or more prefetches are invalid"):
        assert (
            prefetches_have_matching_hashes(BOTH, _other(file_sha1="z" * 40)) is False
        )


@pytest.mark.parametrize("bad_size", ["abc", "1.5", "", None, "0", "-1"])
def test_unconvertible_size_is_rejected_by_validation(bad_size):
    """a size int() cannot convert (or not > 0) is caught by validation first,
    so the size comparison never sees it and nothing raises"""
    with pytest.warns(UserWarning, match="one or more prefetches are invalid"):
        assert (
            prefetches_have_matching_hashes(BOTH, _other(file_size=bad_size)) is False
        )


def test_main_prints_true(capsys):
    """the module example compares a prefetch with itself"""
    matching.main()
    assert capsys.readouterr().out.strip() == "True"


# --- sha512 (#19) ---

SHA512 = "cd" * 64


def test_sha512_match():
    """matching sha512 on both sides passes"""
    one = _other(file_sha512=SHA512)
    assert prefetches_have_matching_hashes(one, dict(one)) is True


def test_sha512_mismatch_fails_even_with_matching_sha256():
    """a different sha512 fails, though sha1 and sha256 match.

    BigFix does not check sha512 next to sha256 (#19), so this is the check.
    """
    with pytest.warns(UserWarning, match="file_sha512 does not match"):
        assert (
            prefetches_have_matching_hashes(
                _other(file_sha512=SHA512), _other(file_sha512="0" * 128)
            )
            is False
        )


def test_sha512_case_insensitive():
    """sha512 is compared case-insensitively"""
    assert (
        prefetches_have_matching_hashes(
            _other(file_sha512=SHA512), _other(file_sha512=SHA512.upper())
        )
        is True
    )


def test_sha512_on_one_side_only_is_ignored():
    """sha512 on only one side is not compared"""
    assert (
        prefetches_have_matching_hashes(_other(file_sha512=SHA512), dict(BOTH)) is True
    )


def test_sha512_alone_is_enough_to_match():
    """when sha512 is the only hash both have, a match passes on it alone"""
    statement = "prefetch unzip.exe sha1:%s size:167936 %s sha512:%s" % (
        SHA1,
        URL,
        SHA512,
    )
    block = (
        "add prefetch item name=unzip.exe size=167936 url=%s sha256=%s sha512=%s"
        % (
            URL,
            SHA256,
            SHA512,
        )
    )
    assert prefetches_have_matching_hashes(statement, block) is True
