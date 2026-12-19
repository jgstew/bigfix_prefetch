"""
This example is how to update a prefetch to add sha256 hashes to a prefetch.

This WILL cause the file to be downloaded over the internet in the prefetch, though the file will not be saved to disk by default.
"""

# pylint: disable=import-error
import besapi

# NOTE: this example requires bigfix_prefetch 2.5.0+
import bigfix_prefetch


def add_sha256(prefetch):
    """the prefetch with a sha256 added, or None to leave it as it is"""
    # pylint: disable=broad-exception-caught
    # catching broad exception on purpose in case of parsing or download error
    try:
        return bigfix_prefetch.prefetch.add_sha256_prefetch(prefetch)
    except Exception as err:
        print(f"ERROR with prefetch: {prefetch}")
        print(err)
        return None


def update_fixlet_prefetch(file_path):
    """update fixlet files"""
    print("update_fixlet_prefetch(file_path)")

    # newline="" keeps the file's own line endings
    with open(file_path, "r", encoding="utf-8", newline="") as file:
        file_contents = file.read()

    # only real prefetch statements and block items change, by line number:
    # not comments, createfile bodies, nohash or dynamic {relevance} items
    file_contents = bigfix_prefetch.prefetch_find.rewrite_prefetches(
        file_contents, add_sha256
    )

    with open(file_path, "w", encoding="utf-8", newline="") as file:
        file.write(file_contents)

    # validate changed bes file with validate-bex-xml module before upload
    # consider writing updated fixlets back to root server
    return file_path


def main():
    """Only called if this script is run directly"""

    bes_conn = besapi.besapi.get_bes_conn_using_config_file()

    fixlets_to_fix_relevance = """ ("fixlet/custom/" & name of site of it & "/" & id of it as string) of fixlets whose( (fixlet flag of it OR task flag of it) AND exists scripts whose(it as lowercase contains "prefetch" AND it as lowercase does not contain "sha256") of actions of it ) of bes custom sites whose(name of it = "Demo") """

    results = bes_conn.session_relevance_array(fixlets_to_fix_relevance)

    print(results)

    for fixlet in results:
        # https://developer.bigfix.com/rest-api/api/fixlet.html
        export_file_path = bes_conn.export_item_by_resource(
            fixlet, "./examples/fixlets_to_fix"
        )
        print(export_file_path)
        update_fixlet_prefetch(export_file_path)


# if called directly, then run this example:
if __name__ == "__main__":
    main()
