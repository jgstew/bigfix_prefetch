# bigfix-prefetch
Python scripts for working with BigFix prefetches

[Tested](https://github.com/jgstew/bigfix_prefetch/actions/workflows/tests.yaml) on Mac, Windows, Linux on Python 3

This does theoretically support Python2 but is no longer tested and validated for Python2.

## Install through pip

`pip install bigfix-prefetch`

- https://pypi.org/project/bigfix-prefetch/


## Prefetch Regex

For either prefetches or prefetch block items:

This assumes prefetch block items can appear in any order, and you already have a line that only contains the prefetch text.

Name of file: ` *(prefetch |add prefetch item .*name=)(\S+) `
Size: ` *(prefetch |add prefetch item ).*size(=|:)(\d+)( |\b)`
SHA1: ` *(prefetch |add prefetch item ).*sha1(=|:)(\S{40})( |\b)`
SHA256: ` *(prefetch |add prefetch item ).*sha256(=|:)(\S{64})( |\b)`
URL: ` *(prefetch .* (http\S+)|add prefetch item .*url=(\S+))( |\b)`
- Prefetch block: ` *add prefetch item .*url=(\S+)( |\b)`
- Prefetch: ` *prefetch .*size:\d+ (\S+)( |\b)`

See also: src/bigfix_prefetch/prefetch_parse.py

## Validating a prefetch

```python
from bigfix_prefetch.prefetch_validate import check_prefetch, validate_prefetch

validate_prefetch(line)  # True or False; the reasons are warned
check_prefetch(line)     # {"valid": bool, "problems": [{"code", "severity", "message"}]}
```

Both take a prefetch line (statement or block item) or a parsed dictionary,
and the options `sha256_required=False` and `strict=False`. A prefetch is
valid when none of its problems has severity `error`. `check_prefetch()` does
not warn and does not change a dictionary it is given. `validate_prefetch()`
warns each problem's message in order, up to the first error, as its own
warnings always were. Since 1.3.0 it no longer also passes on
`parse_prefetch()`'s warnings, which only repeated the same reasons;
`parse_prefetch()` itself still warns.

Match on the codes, not on the message text. A code keeps its meaning and is
never reused:

| Code | Severity | Meaning |
|---|---|---|
| `empty` | error | the prefetch is empty, `None` or falsy |
| `unparsable` | error | the line could not be parsed |
| `size-missing` | error | there is no size |
| `size-not-positive` | error | the size is not an integer greater than 0 |
| `sha1-missing` | error in a statement, else info | there is no sha1; in a block item, sha256 is then required |
| `sha1-bad-length` | error | sha1 is a string, but not 40 characters long |
| `sha1-not-hex` | error | sha1 is not 40 hexadecimal characters (and not a wrong-length string) |
| `sha256-missing` | info, or error when sha256 is required | there is no sha256 |
| `sha256-bad-length` | error | sha256 is a string, but not 64 characters long |
| `sha256-not-hex` | error | sha256 is not 64 hexadecimal characters (and not a wrong-length string) |
| `nohash` | info | the line is an `add nohash prefetch item`; it has no size or hashes, so it also gets `size-missing` and is not valid |
| `stray-text` | info, or error with `strict=True` | the line has text its syntax does not define |
| `name-invalid` | error | the file name does not work on every file system |

`validate_prefetch()` does not warn the info-only `nohash` and `stray-text`
problems, so they add no warnings to lines that passed before.

### Stray text

`stray_tokens(line)` lists the tokens the line's syntax does not define. A
statement is `prefetch <name>` followed only by `sha1:`, `sha256:`, `size:`
and one URL; a block item is `add prefetch item` (or `add nohash prefetch
item`) followed only by `name=`, `sha1=`, `sha256=`, `size=` and `url=`. Field
names match in any case, each field may appear only once (a repeat, such as a
second URL, is stray: the parser uses the first), a `// comment` after
whitespace ends the line, and a
`{relevance substitution}` counts as one token even with spaces in it. The
allowed fields are in `PREFETCH_FIELDS`.

### File names

`file_name_problem(name)` returns why a name is not portable, or `None`. A
name must not be empty, `.` or `..`; must have no whitespace or control
characters and none of `< > : " / \ | ? *`; must not end in `.`; must not be a
device name Windows reserves (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`,
`LPT1`-`LPT9`, and `COM`/`LPT` with a superscript 1, 2 or 3, in any case, with
or without an extension); and must be at most 255 bytes in UTF-8. That is 255
characters for a plain ASCII name, but fewer for a name with non-ASCII
characters, which take 2 to 4 bytes each (255 bytes is the ext4 limit). A name that
is not a string (in a dictionary) is rejected. A name with a `{relevance substitution}` is not checked.
In a line, a name that a space split (`prefetch my file.exe ...`) is checked
as written, so it fails.

## Related:
- https://github.com/jgstew/generate_bes_from_template

## Running the tests

```bash
pip install pytest pytest-cov
python -m pytest --cov              # test ./src, offline, with coverage
python -m pytest --test-pip --cov   # test the installed package instead
python -m pytest --network          # also run the tests that use the internet
```
