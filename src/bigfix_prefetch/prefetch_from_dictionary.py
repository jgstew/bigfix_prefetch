#!/usr/bin/env python
"""This script takes a python dictionary and formats it into a bigfix prefetch

From: https://github.com/jgstew/bigfix_prefetch/blob/master/prefetch_from_dictionary.py

This is the opposite of parse_prefech.py

Related:
- https://github.com/jgstew/generate_bes_from_template/blob/master/action_prefetch_from_template.py # pylint: disable=line-too-long
"""

# kept for callers that used them; they need every field, including sha1
FORMAT_PREFETCH_STATEMENT = "prefetch {file_name} \
sha1:{file_sha1} \
size:{file_size} \
{download_url}"
FORMAT_PREFETCH_BLOCK_ITEM = "add prefetch item name={file_name} \
sha1={file_sha1} \
size={file_size} \
url={download_url}"

# the fields in the order they are written; sha1 is left out when missing
# (#23), and sha256 and sha512, when present, come after the url, in that order
STATEMENT_FIELDS = (
    ("file_sha1", "sha1:"),
    ("file_size", "size:"),
    ("download_url", ""),
    ("file_sha256", "sha256:"),
    ("file_sha512", "sha512:"),
)
BLOCK_ITEM_FIELDS = (
    ("file_sha1", "sha1="),
    ("file_size", "size="),
    ("download_url", "url="),
    ("file_sha256", "sha256="),
    ("file_sha512", "sha512="),
)
REQUIRED_KEYS = ("file_name", "file_size", "download_url")


def prefetch_from_dictionary(prefetch_dictionary, prefetch_type=None):
    """Turn Python Dictionary into BigFix Prefetch String

    file_name, file_size and download_url are required (KeyError if one is
    missing). file_sha1, file_sha256 and file_sha512 are each written only
    when present and not None.
    """
    if not prefetch_type:
        # default to 'statement' if no other type given
        prefetch_type = prefetch_dictionary.get("prefetch_type", "statement")
    for key in REQUIRED_KEYS:
        if prefetch_dictionary.get(key) is None:
            raise KeyError(key)

    # prefetch_type must be either `block` or `statement`
    if prefetch_type == "block":
        parts = ["add prefetch item name=" + str(prefetch_dictionary["file_name"])]
        fields = BLOCK_ITEM_FIELDS
    else:
        parts = ["prefetch " + str(prefetch_dictionary["file_name"])]
        fields = STATEMENT_FIELDS
    for key, prefix in fields:
        value = prefetch_dictionary.get(key)
        if value is not None:
            parts.append(prefix + str(value))
    return " ".join(parts)


def main():
    """Only called if this script is run directly"""
    prefetch_dictionary = {
        "file_name": "unzip.exe",
        "file_size": "167936",
        "file_sha1": "e1652b058195db3f5f754b7ab430652ae04a50b8",
        "download_url": "http://software.bigfix.com/download/redist/unzip-5.52.exe",
    }
    print(prefetch_from_dictionary(prefetch_dictionary))
    prefetch_dictionary["prefetch_type"] = "block"
    print(prefetch_from_dictionary(prefetch_dictionary))


# if called directly, then run this example:
if __name__ == "__main__":
    main()
