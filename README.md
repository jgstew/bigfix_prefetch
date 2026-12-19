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
SHA512: ` *(prefetch |add prefetch item ).*sha512(=|:)(\S{128})( |\b)`
URL: ` *(prefetch .* (http\S+)|add prefetch item .*url=(\S+))( |\b)`
- Prefetch block: ` *add prefetch item .*url=(\S+)( |\b)`
- Prefetch: ` *prefetch .*size:\d+ (\S+)( |\b)`

See also: src/bigfix_prefetch/prefetch_parse.py

## SHA512

Since 2.1.0, generated prefetches include sha512 after sha256 by default:

```
prefetch a.exe sha1:<40 hex> size:5 https://e.com/a.exe sha256:<64 hex> sha512:<128 hex>
add prefetch item name=a.exe sha1=<40 hex> size=5 url=https://e.com/a.exe sha256=<64 hex> sha512=<128 hex>
```

BigFix 10.x and 11.0.7 clients accept sha512 in both spellings, so it is safe
to add now and ready for root servers that require it later. To leave it out,
pass `include_sha512=False` to `url_to_prefetch()`, `file_to_prefetch()`,
`prefetch()` or `add_sha256_prefetch()`, or `--no-sha512` on the command line.

`add_sha512_prefetch(line)` adds sha512 (and sha256, if missing) to an existing
prefetch, the same way `add_sha256_prefetch()` adds sha256: it downloads the
file, checks it against the size and every hash the line has, and returns the
line with the new hashes after the URL.

On a default root server, BigFix checks sha512 only when it is the line's only
hash: a wrong sha512 next to a correct sha256 is not caught by BigFix
([#19](https://github.com/jgstew/bigfix_prefetch/issues/19)). This library
does check it: `prefetches_have_matching_hashes()` compares sha512 when both
prefetches have it, so `prefetch()` and `add_sha512_prefetch()` reject a wrong
one.

## Validating a prefetch

```python
from bigfix_prefetch.prefetch_validate import check_prefetch, validate_prefetch

validate_prefetch(line)  # True or False; the reasons are warned
check_prefetch(line)     # {"valid": bool, "problems": [{"code", "severity", "message"}]}
                         # severity is "error", "warning" or "info"
```

Both take a prefetch line (statement or block item) or a parsed dictionary,
and the options `sha256_required=False`, `strict=False` and
`sha512_required=False`. sha512 is optional: its absence is reported only when
it is required. A prefetch is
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
| `sha1-missing` | info, or error when stray text looks like a misspelled sha1 | there is no sha1; a sha256 is then required, unless there is a sha512 |
| `sha1-bad-length` | error | sha1 is a string, but not 40 characters long |
| `sha1-not-hex` | error | sha1 is not 40 hexadecimal characters (and not a wrong-length string) |
| `sha256-missing` | info, or error when sha256 is required | there is no sha256 |
| `sha256-bad-length` | error | sha256 is a string, but not 64 characters long |
| `sha256-not-hex` | error | sha256 is not 64 hexadecimal characters (and not a wrong-length string) |
| `nohash` | info | the line is an `add nohash prefetch item`; it has no size or hashes, so it also gets `size-missing` and is not valid |
| `stray-text` | info, or error with `strict=True` | the line has text its syntax does not define |
| `name-invalid` | error | the file name does not work on every file system |
| `sha512-missing` | error, only when sha512 is required | there is no sha512 |
| `sha512-bad-length` | error | sha512 is a string, but not 128 characters long |
| `sha512-not-hex` | error | sha512 is not 128 hexadecimal characters (and not a wrong-length string) |
| `field-name-case` | warning, or error for a statement's `size:` | a field name is not lowercase; see [Field name case](#field-name-case) |
| `command-case` | warning | the `prefetch` or `add [nohash] prefetch item` command is not lowercase |

`validate_prefetch()` does not warn the info-only `nohash` and `stray-text`
problems, so they add no warnings to lines that passed before.

### Stray text

`stray_tokens(line)` lists the tokens the line's syntax does not define. A
statement is `prefetch <name>` followed only by `sha1:`, `sha256:`,
`sha512:`, `size:` and one URL; a block item is `add prefetch item` (or `add
nohash prefetch item`) followed only by `name=`, `sha1=`, `sha256=`,
`sha512=`, `size=` and `url=`. Field
names match in any case, and each field may appear only once. When a field
appears more than once, the client reads the **last** copy, so the earlier
copies are stray, and `parse_prefetch()` reads the last copy too. A
statement's second URL is stray. A `// comment` after whitespace ends the
line, and a `{relevance substitution}` counts as one token even with spaces in
it. The allowed fields are in `PREFETCH_FIELDS`.

`parse_prefetch()` reads its fields from these same tokens. A line that
starts with `add prefetch item` or `add nohash prefetch item` (in any case) is
a block item, and any other line is a statement, so field-like text inside a
URL, such as `?size=9999` or `Size:9999` in a query string, stays part of the
URL.

### Field name case

Field names are lowercase by convention. `parse_prefetch()` reads them in any
case, and ignores a trailing `// comment` the same way `stray_tokens()` does.
`check_prefetch()` reports each field name that is not lowercase as
`field-name-case`, including a repeated copy the client ignores:

- **error** for a statement's `size:` (such as `SIZE:` or `SiZe:`): a BigFix
  11.0.7.61 client rejects the whole line with "Prefetch command syntax error."
- **warning** for every other field: the client accepts `SHA1:`, `SHA256:`,
  `ShA256:`, `SHA512:` in a statement, and any case in a block item, but it
  breaks convention. A warning does not make a prefetch invalid, and
  `validate_prefetch()` warns it.

The fields that must be lowercase are in `LOWERCASE_REQUIRED`.

The commands are lowercase by convention too. The client accepts `prefetch`,
`add prefetch item` and `add nohash prefetch item` in any case (`PREFETCH`,
`pReFeTcH`, `Add Prefetch Item`, `ADD NOHASH PREFETCH ITEM`), so a command that
is not lowercase is a `command-case` **warning**.

These results come from test actions on a real client; see
[#35](https://github.com/jgstew/bigfix_prefetch/issues/35).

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

## Repairing a prefetch

`repair_prefetch(line)` fixes the two mistakes that can only mean one thing,
offline and without warnings, and returns the repaired line, or `None` if
there is nothing to repair:

- **A hash field name typo**, keyed on the length of its value: `sha2` or
  `sha25` with 64 hex characters becomes `sha256`, and `sha5` or `sha51` with
  128 becomes `sha512`, in any case. The separator must match the spelling
  (`:` in a statement, `=` in a block item), and the line must not already
  have that field. A BigFix 11.0.7.61 client rejects `sha2:` with a syntax
  error that fails the whole action.
- **Raw spaces in the URL.** The words after the URL, up to the next field or
  field-shaped token (`word:` or `word=`), are joined to it with `%20` for
  each space. A tab in a gap, or a `{relevance substitution}`, means no change.

Everything else is kept byte for byte, including a trailing `// comment`.

```python
>>> repair_prefetch("add prefetch item name=a.exe size=5 url=https://e.com/My File.exe sha2=<64 hex>")
'add prefetch item name=a.exe size=5 url=https://e.com/My%20File.exe sha256=<64 hex>'
```

## Finding prefetch lines

`find_prefetches(actionscript)` returns `(line number, line, kind)` for each
real prefetch line, where kind is `statement`, `block`, `nohash` or `dynamic`
(a line with a `{relevance substitution}`). It skips `//` comment lines, lines
that only mention the word, and the body of `createfile until <MARKER>` up to
the line equal to the marker. Commands match in any case. Line numbers count
LF, CRLF and lone CR line endings.

`rewrite_prefetches(actionscript, fix, kinds=("statement", "block"))` applies
`fix` to those lines by line number, keeping the indent, the other lines and
the line endings, so the same text in a comment or a `createfile` body is
never changed. `mixes_statements_and_block(found)` is `True` when one action
has both prefetch statements and block items, which the client rejects.

## Upgrading a prefetch to https

`upgrade_prefetch_to_https(line)` changes an `http://` URL to `https://` only
when the https copy is provably the same file:

1. a HEAD request's Content-Length, when given, must equal the prefetch's
   size, before anything is downloaded (a server that rejects HEAD is asked
   with a GET instead);
2. one GET, with TLS verified, reads at most size + 1 bytes, and no redirect
   may leave https;
3. the size and every hash the prefetch has must match.

`add_hashes_and_https(line, include_sha512=True)` does the same and also adds
a missing sha256 and sha512 from that one download. If the https copy fails a
check, it adds them over the original URL instead, still checked against the
size and the hashes the line has.

Both return `{"prefetch": line, "applied": [...], "reasons": {...}}`, where
`applied` lists the fixes made (`https`, `sha256`, `sha512`) and `reasons`
says why each other fix was not made. Only the scheme and the added hashes
change. A line with a `{relevance substitution}`, a nohash item, a line with
no size or no hash, or one that does not parse is returned unchanged without
any download.

## Related:
- https://github.com/jgstew/generate_bes_from_template

## Running the tests

```bash
pip install pytest pytest-cov
python -m pytest --cov              # test ./src, offline, with coverage
python -m pytest --test-pip --cov   # test the installed package instead
python -m pytest --network          # also run the tests that use the internet
```
