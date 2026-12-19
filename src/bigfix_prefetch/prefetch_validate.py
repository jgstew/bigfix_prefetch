#!/usr/bin/env python
"""
This script takes a bigfix prefetch and validates it

BigFix Prefetches:
    - Must have size
        - int or int(string) greater than 0
    - Should have sha1, but neither spelling requires it (info if missing)
        - without sha1, must have sha256 or sha512 so the download is checked
        - string of exactly 40 hexadecimal characters - case insensitive
    - Must have sha256 to work with enhanced security (warn-optional-missing)
        - string of exactly 64 hexadecimal characters - case insensitive
    - May have sha512 (BigFix 10.x and later accept it); with
      sha512_required=True, must have it
        - string of exactly 128 hexadecimal characters - case insensitive

    - Must have a file name that works on every file system, if it has one
        - see file_name_problem()
    - With strict=True, must have no text its syntax does not define
        - see stray_tokens()

If enhanced security is a requirement, then SHA256 warnings become exceptions

MD5 is never used, only provided for use with IOCs or similar weak validation

check_prefetch() returns the problems as stable codes; validate_prefetch()
returns a bool and warns the problems' messages.
"""

import os.path
import re
import site
import warnings

# add the module path
site.addsitedir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# import bigfix_prefetch.prefetch_parse  # pylint: disable=import-error,wrong-import-position

from bigfix_prefetch import prefetch_parse
from bigfix_prefetch.prefetch_parse import (
    BLOCK_PREFIX_RE,
    NOHASH_PREFIX_RE,
    field_name,
    line_tokens,
    parse_prefetch,
    sort_tokens,
)

# (dictionary key, display name, number of hex characters)
HASH_LENGTHS = (
    ("file_sha1", "sha1", 40),
    ("file_sha256", "sha256", 64),
    ("file_sha512", "sha512", 128),
)

# The fields each syntax defines; the parser owns the list, and it stays part
# of this module's API too (the same dictionary, not a copy)
PREFETCH_FIELDS = prefetch_parse.PREFETCH_FIELDS

# The fields a client rejects in any case but lowercase: a BigFix 11.0.7.61
# client gives "Prefetch command syntax error." for a statement's SIZE: or
# SiZe:, but accepts every other field name in any case (#35). Any other
# non-lowercase field name is only a warning, for breaking convention.
HASH_KEYS = ("file_sha1", "file_sha256", "file_sha512")
# `sha1:`/`sha1=` in the wrong spelling or with a bad value, a near miss such
# as `sh1:` or `sha:`, or any field-shaped token with a 40 hex character value
SHA1_LOOKALIKE_RE = re.compile(
    r"(?:s?h?a?1?[:=]|sha1|\w+[:=][0-9a-f]{40}\Z|[0-9a-f]{40}\Z)", re.IGNORECASE
)
LOWERCASE_REQUIRED = {
    "statement": ("size",),
    "block": (),
}

# The problem codes check_prefetch() reports. They are part of the API: a code
# keeps its meaning, and is never reused for something else.
PROBLEM_CODES = (
    "empty",
    "unparsable",
    "size-missing",
    "size-not-positive",
    "sha1-missing",
    "sha1-bad-length",
    "sha1-not-hex",
    "sha256-missing",
    "sha256-bad-length",
    "sha256-not-hex",
    "nohash",
    "stray-text",
    "name-invalid",
    "sha512-missing",
    "sha512-bad-length",
    "sha512-not-hex",
    "field-name-case",
    "command-case",
)

# info-only codes that validate_prefetch() does not turn into warnings, so its
# warnings stay as they were before these codes existed
NOT_WARNED_CODES = ("nohash", "stray-text")

DICT_NOTE = "NOTE: source was a prefetch dictionary already"

# (pattern, re flags, reason) for file names that fail on some file system
NAME_RULES = (
    (r"\A\.{0,2}\Z", 0, "%r is empty, '.' or '..'"),
    (r"[\x00-\x1f\x7f]", 0, "%r has a control character"),
    (r"\s", 0, "%r has whitespace"),
    (r'[<>:"/\\|?*]', 0, "%r has a character Windows does not allow"),
    (r"\.\Z", 0, "%r ends with '.'"),
    (
        r"\A(?:CON|PRN|AUX|NUL|COM[1-9\u00b9\u00b2\u00b3]|LPT[1-9\u00b9\u00b2\u00b3])(?:\.|\Z)",
        re.IGNORECASE,
        "%r is a device name Windows reserves",
    ),
)
NAME_MAX_BYTES = 255


def is_hex_hash(value, length):
    """True if value is a string of exactly `length` hexadecimal characters"""
    try:
        return re.match(r"[0-9A-Fa-f]{%d}\Z" % length, value) is not None
    except TypeError:
        return False


def file_name_problem(name):
    """Return why `name` is not a portable file name, or None if it is.

    A portable name works on every file system a BigFix client writes to:
    not empty, `.` or `..`; no whitespace or control characters; none of
    < > : " / \\ | ? *; not ending in `.`; not a device name Windows reserves
    (CON, PRN, AUX, NUL, COM1-COM9, LPT1-LPT9, with or without an extension);
    at most 255 bytes in UTF-8, which is 255 characters for a plain ASCII
    name but fewer for one with non-ASCII characters, which take 2 to 4 bytes
    each. A name with a `{relevance}` substitution is not checked, because it
    is only known when the client runs.
    """
    if not isinstance(name, str):
        return "%r is not a string" % (name,)
    if "{" in name:
        return None
    for pattern, flags, reason in NAME_RULES:
        if re.search(pattern, name, flags):
            return reason % name
    if len(name.encode("utf-8")) > NAME_MAX_BYTES:
        return (
            "%r is longer than %d bytes in UTF-8 (%d characters if all ASCII; "
            "non-ASCII characters take 2 to 4 bytes each)"
            % (name, NAME_MAX_BYTES, NAME_MAX_BYTES)
        )
    return None


def stray_tokens(prefetch):
    """Return the tokens of a prefetch line that its syntax does not define.

    A statement is `prefetch <name>` then only sha1:, sha256:, sha512:, size:
    and the URL; a block item is `add prefetch item` (or `add nohash prefetch
    item`) then only name=, sha1=, sha256=, sha512=, size= and url=. Each
    field may appear once; for a repeat, the client reads the last copy, so
    the earlier copies are stray (see sort_tokens()). A statement's second URL
    is stray. A `// comment` after whitespace ends the line. Anything that is not a
    string has no tokens.
    """
    if not isinstance(prefetch, str):
        return []
    return sort_tokens(prefetch)[2]


def _field_case_problems(line):
    """a problem for each token that names a field, read or repeated, whose
    name is not lowercase: an error where the client requires lowercase, else
    a warning"""
    prefetch_type, _, _, named = sort_tokens(line)
    problems = []
    for field, token in named:
        if field == "url" and prefetch_type == "statement":
            continue  # a statement's URL has no field name
        written = token[: len(field) + 1]
        if written == written.lower():
            continue
        if field in LOWERCASE_REQUIRED[prefetch_type]:
            problems.append(
                _problem(
                    "field-name-case",
                    "error",
                    "ERROR: a prefetch %s rejects a field name that is not "
                    "lowercase: %s" % (prefetch_type, written),
                )
            )
        else:
            problems.append(
                _problem(
                    "field-name-case",
                    "warning",
                    "WARNING: prefetch field names are lowercase by convention: "
                    + written,
                )
            )
    return problems


def _command_case_problems(line):
    """a warning if the prefetch command is not lowercase; the client accepts
    any case (fixtures 134, 139 and 169-172), but lowercase is the convention"""
    prefix = BLOCK_PREFIX_RE.match(line)
    if prefix:
        written = " ".join(prefix.group().split())
    else:
        tokens = line_tokens(line)
        written = tokens[0] if tokens and tokens[0].lower() == "prefetch" else ""
    if written == written.lower():
        return []
    return [
        _problem(
            "command-case",
            "warning",
            "WARNING: prefetch commands are lowercase by convention: " + written,
        )
    ]


def _name_as_written(line):
    """the name in a line, with any words a space split off the end of it

    `prefetch my file.exe sha1:...` parses as the name `my`; the name the
    author wrote is `my file.exe`. Words that look like a field (with `=`
    or `:`) are stray text, not part of the name.
    """
    prefix = BLOCK_PREFIX_RE.match(line)
    if prefix:
        prefetch_type = "block"
        tokens = line_tokens(line[prefix.end() :])
        # the last name= token, which the client reads (a missing one gives
        # an empty name)
        starts = [i for i, token in enumerate(tokens) if token.lower()[:5] == "name="]
        start = starts[-1] if starts else len(tokens)
        parts = [token[5:] for token in tokens[start : start + 1]]
    else:
        prefetch_type = "statement"
        tokens = line_tokens(line)
        start = 1
        parts = tokens[1:2]
    for token in tokens[start + 1 :]:
        if field_name(token, prefetch_type) or "=" in token or ":" in token:
            break
        parts.append(token)
    return " ".join(parts)


def _problem(code, severity, message):
    """one problem in a check_prefetch() result"""
    return {"code": code, "severity": severity, "message": message}


def _hash_format_problems(parsed):
    """problems with the hashes that are present"""
    problems = []
    for hash_key, hash_name, hash_length in HASH_LENGTHS:
        if hash_key not in parsed:
            continue
        value = parsed[hash_key]
        # a {relevance substitution} is only known when the client evaluates
        # it (a dynamic prefetch), so it cannot be checked here
        if is_hex_hash(value, hash_length) or (isinstance(value, str) and "{" in value):
            continue
        if isinstance(value, str) and len(value) != hash_length:
            code = hash_name + "-bad-length"
        else:
            code = hash_name + "-not-hex"
        problems.append(
            _problem(
                code,
                "error",
                "ERROR: %s must be exactly %d hexadecimal characters: %r"
                % (hash_name, hash_length, value),
            )
        )
    return problems


def _size_problems(parsed):
    """problems with the size: missing, or not an integer > 0"""
    if "file_size" not in parsed:
        return [
            _problem(
                "size-missing",
                "error",
                "ERROR: prefetch size is missing\n" + str(parsed["raw_prefetch"]),
            )
        ]
    try:
        file_size = int(parsed["file_size"])
    except (TypeError, ValueError):
        file_size = 0
    if file_size <= 0:
        return [
            _problem(
                "size-not-positive",
                "error",
                "ERROR: prefetch size is invalid\n" + str(parsed["raw_prefetch"]),
            )
        ]
    return []


def _sha1_lookalikes(line):
    """stray tokens that look like a misspelled or misplaced sha1"""
    if line is None:
        return []
    return [token for token in stray_tokens(line) if SHA1_LOOKALIKE_RE.match(token)]


def _missing_hash_problems(parsed, sha256_required, line=None):
    """problems with missing hashes"""
    problems = []
    only_hash = ""
    if "file_sha1" not in parsed:
        # sha1 is optional in a statement (fixtures 132 and 136) and in a block
        # item, but then another hash must check the download: sha256, or a
        # sha512 on its own (fixture 136). A stray token that looks like a sha1
        # is a typo, not a choice to leave sha1 out, so it is an error.
        lookalikes = _sha1_lookalikes(line)
        if lookalikes:
            problems.append(
                _problem(
                    "sha1-missing",
                    "error",
                    "ERROR: sha1 is missing, and this looks like a misspelled "
                    "sha1: " + ", ".join(lookalikes),
                )
            )
        else:
            problems.append(
                _problem(
                    "sha1-missing", "info", "Info: sha1 is missing, which is unusual"
                )
            )
        if "file_sha512" not in parsed:
            sha256_required = True
            only_hash = ", and there is no sha1 or sha512 to check the download"
    if "file_sha256" not in parsed:
        if sha256_required:
            problems.append(
                _problem(
                    "sha256-missing",
                    "error",
                    "ERROR: sha256 is missing but required%s\n" % only_hash
                    + str(parsed["raw_prefetch"]),
                )
            )
        else:
            problems.append(
                _problem(
                    "sha256-missing",
                    "info",
                    "INFO: sha256 is recommended, but missing. "
                    "Please add it for future requirements.",
                )
            )
    return problems


def _sha512_missing_problems(parsed, sha512_required):
    """a problem if sha512 is required but missing; it is optional otherwise"""
    if not sha512_required or "file_sha512" in parsed:
        return []
    return [
        _problem(
            "sha512-missing",
            "error",
            "ERROR: sha512 is missing but required\n" + str(parsed["raw_prefetch"]),
        )
    ]


def _line_problems(line, parsed, strict):
    """problems only a line can have: stray text, field name case, and a
    name split by a space"""
    problems = []
    stray = stray_tokens(line)
    if stray:
        severity = "error" if strict else "info"
        problems.append(
            _problem(
                "stray-text",
                severity,
                "%s: prefetch has text its syntax does not define: %s"
                % (severity.upper(), ", ".join(stray)),
            )
        )
    problems.extend(_command_case_problems(line))
    problems.extend(_field_case_problems(line))
    # the name as written, with any words a space split off the parsed name;
    # a nohash item has no size, so the parser did not read its name at all
    if "file_name" in parsed or NOHASH_PREFIX_RE.match(line):
        name = _name_as_written(line)
        if name:
            problems.extend(_name_problems(name))
    return problems


def _name_problems(name):
    """a problem if the file name is not portable"""
    reason = file_name_problem(name)
    if reason is None:
        return []
    return [
        _problem(
            "name-invalid",
            "error",
            "ERROR: prefetch file_name is not portable: " + reason,
        )
    ]


def _result(problems):
    """a check_prefetch() result: valid unless a problem is an error"""
    valid = not [p for p in problems if p["severity"] == "error"]
    return {"valid": valid, "problems": problems}


def check_prefetch(
    prefetch, sha256_required=False, strict=False, sha512_required=False
):
    """Check a BigFix prefetch, as a line or a parsed dictionary.

    Returns {"valid": bool, "problems": [problem, ...]}, where each problem is
    {"code": str, "severity": "error", "warning" or "info", "message": str}.
    The prefetch is valid when no problem is an error. Codes are listed in
    PROBLEM_CODES and in the README; match on codes, not on message text.

    sha256_required=True makes a missing sha256 an error, and
    sha512_required=True a missing sha512 (by default sha512 is optional and
    its absence is not reported). strict=True makes text that the line's
    syntax does not define (see stray_tokens()) an error; otherwise it is
    info. A field name that is not lowercase is a warning, or an error where
    the client requires lowercase (see LOWERCASE_REQUIRED), and a prefetch
    command that is not lowercase is a warning. A dictionary input is not
    changed. Unlike parse_prefetch() and validate_prefetch(), this function
    does not warn.
    """
    if not prefetch:
        return _result(
            [_problem("empty", "error", "ERROR: prefetch is empty or invalid")]
        )

    if isinstance(prefetch, dict):
        # a hash set to None is missing, as prefetch_from_dictionary() treats it
        parsed = dict(
            (key, value)
            for key, value in prefetch.items()
            if value is not None or key not in HASH_KEYS
        )
        parsed.setdefault("raw_prefetch", DICT_NOTE)
        line = None
    else:
        line = prefetch
        try:
            # parse_prefetch's warnings repeat the problems reported here
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                parsed = parse_prefetch(line)
        except AttributeError as err:
            if str(err) != "'NoneType' object has no attribute 'group'":
                raise
            message = "ERROR: prefetch is invalid, could not be parsed\n"
            return _result(
                [_problem("unparsable", "error", message + line + "\n" + str(err))]
            )

    problems = []
    if line is not None and NOHASH_PREFIX_RE.match(line):
        problems.append(
            _problem(
                "nohash",
                "info",
                "INFO: nohash prefetch item: it has no size or hashes, "
                "so its download cannot be checked",
            )
        )
    problems.extend(_hash_format_problems(parsed))
    problems.extend(_size_problems(parsed))
    problems.extend(_missing_hash_problems(parsed, sha256_required, line))
    problems.extend(_sha512_missing_problems(parsed, sha512_required))
    if line is None:
        if "file_name" in parsed:
            problems.extend(_name_problems(parsed["file_name"]))
    else:
        problems.extend(_line_problems(line, parsed, strict))
    return _result(problems)


def validate_prefetch(
    prefetch_test, sha256_required=False, strict=False, sha512_required=False
):
    """Validate the BigFix Prefetch: True if valid, else False.

    The reasons are warned with warnings.warn(), as before; check_prefetch()
    returns them as problem codes instead. Problems are warned in order up to
    the first error. strict=True also rejects text the line's syntax does not
    define, and sha512_required=True requires a sha512. A dictionary input
    without raw_prefetch gets a note there.
    """
    if (
        prefetch_test
        and isinstance(prefetch_test, dict)
        and "raw_prefetch" not in prefetch_test
    ):
        # kept for callers that relied on it
        prefetch_test["raw_prefetch"] = DICT_NOTE

    result = check_prefetch(prefetch_test, sha256_required, strict, sha512_required)
    for problem in result["problems"]:
        if problem["severity"] == "info" and problem["code"] in NOT_WARNED_CODES:
            continue
        warnings.warn(problem["message"])
        if problem["severity"] == "error":
            break  # validate_prefetch stopped at the first error
    return result["valid"]


def main():
    """Only called if this script is run directly"""
    prefetch_dictionary_valid = {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": "e1652b058195db3f5f754b7ab430652ae04a50b8",
        "file_sha256": "8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a",
        "download_url": "http://software.bigfix.com/download/redist/unzip-5.52.exe",
    }
    print(validate_prefetch(prefetch_dictionary_valid))
    # pylint: disable=line-too-long
    # print(validate_prefetch("add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=167936 url=http://software.bigfix.com/download/redist/unzip-5.52.exe"))
    # print(validate_prefetch("add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=0 url=http://software.bigfix.com/download/redist/unzip-5.52.exe"))
    # print(validate_prefetch("add prefetch item name=unzip.exe sha256=8d9b5190aace52a1db1ac73a65ee9999c329157c8e88f61a772433323d6b7a4a size=ABC url=http://software.bigfix.com/download/redist/unzip-5.52.exe"))
    # print(validate_prefetch('prefetch file.txt sha1:4cbd040533a2f43fc6691d773d510cda70f41264 size:5 http://unknown sha256:41af286dc0b172ed2f1ca934fd2278de4a1192302ffa07087cea2682e7d3'))
    # print("prefetch google.com sha1:f5c694d8dc2804e1fa61515a40b4088e5cd0b91c size:13794 http://google.com/google.com sha256:6378c533fa5224f21b177e72f172a949a5b16c6aad9be625435a0a797c0d31b0")
    # print(validate_prefetch("prefetch google.com sha1:f5c694d8dc2804e1fa61515a40b4088e5cd0b91c size:13794 http://google.com/google.com sha256:6378c533fa5224f21b177e72f172a949a5b16c6aad9be625435a0a797c0d31b0"))


# if called directly, then run this example:
if __name__ == "__main__":
    main()
