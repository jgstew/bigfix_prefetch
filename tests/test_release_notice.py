"""tests for the release notice (#44): while .github/release-notice.md
exists, every release made by tag_and_release.yaml starts with it, and it
names each breaking change still to be delivered or just delivered

A change PR (#43, #20) turns its "Upcoming" entry into a "Delivered in this
release" entry; once that release ships, the entry is removed from the
notice and from NOTICE_CHANGES below. The notice is deleted when
NOTICE_CHANGES is empty.
"""

import os
import re
import shutil
import subprocess
import textwrap

import pytest

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTICE = os.path.join(REPO_DIR, ".github", "release-notice.md")
WORKFLOW = os.path.join(REPO_DIR, ".github", "workflows", "tag_and_release.yaml")

# each change the notice must name: a description and the patterns that
# must all appear in the notice
NOTICE_CHANGES = {
    "minimum Python becomes 3.11.5 (#43)": [
        r"Python",
        r"\b3\.11\.5 or newer\b",
        r"#43\b",
    ],
    "repo renamed jgstew/bigfix_prefetch to jgstew/bigfix-prefetch (#20)": [
        r"jgstew/bigfix_prefetch\b",
        r"jgstew/bigfix-prefetch\b",
        r"#20\b",
    ],
    "default branch renamed master to main (#43)": [
        r"\bmaster\b",
        r"\bmain\b",
        r"git branch -m master main",
        r"git branch -u origin/main main",
        r"git remote set-head origin -a",
    ],
}

BASH = shutil.which("bash")


def read(path):
    """the text of a file in the repo"""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def release_script():
    """the run: block of the "Create GitHub release" step, dedented"""
    workflow = read(WORKFLOW)
    match = re.search(
        r"- name: Create GitHub release\n(?:.*\n)*?\s+run: \|\n((?:\s{10}.*\n|\n)+)",
        workflow,
    )
    assert match, "no run: | block in the Create GitHub release step"
    return textwrap.dedent(match.group(1))


def run_release_step(tmp_path, with_notice):
    """run the release step's script in tmp_path with a stub gh that
    writes its arguments one per line, and return them"""
    work = tmp_path / "work"
    (work / "dist").mkdir(parents=True)
    (work / "dist" / "x.whl").write_text("")
    if with_notice:
        (work / ".github").mkdir()
        (work / ".github" / "release-notice.md").write_text("## notice\n")
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    args_file = tmp_path / "gh-args"
    stub = stub_dir / "gh"
    stub.write_text('#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n' % args_file)
    stub.chmod(0o755)
    env = dict(os.environ)
    env.update(
        PATH=str(stub_dir) + os.pathsep + env.get("PATH", ""),
        TAG="v9.9.9",
        GITHUB_SHA="0123abc",
        GH_TOKEN="<GH_TOKEN>",
    )
    # GitHub runs a shell: bash step as bash --noprofile --norc -eo pipefail
    subprocess.run(
        [BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", release_script()],
        cwd=str(work),
        env=env,
        check=True,
    )
    return args_file.read_text().splitlines()


GH_ARGS = [
    "release",
    "create",
    "v9.9.9",
    "dist/x.whl",
    "--target",
    "0123abc",
    "--title",
    "v9.9.9",
    "--generate-notes",
]

# GitHub's ubuntu runner has bash; on Windows, bash may be WSL's, which
# cannot run this stub
needs_bash = pytest.mark.skipif(
    BASH is None or os.name == "nt", reason="needs bash on a POSIX system"
)


@needs_bash
def test_release_step_passes_notice(tmp_path):
    """with the notice, the release notes start with it and the generated
    notes stay below it"""
    args = run_release_step(tmp_path, with_notice=True)
    assert args == GH_ARGS + ["--notes-file", ".github/release-notice.md"]


@needs_bash
def test_release_step_without_notice(tmp_path):
    """without the notice, the release is made as before it was added, so
    deleting it once nothing is pending does not break releases"""
    assert run_release_step(tmp_path, with_notice=False) == GH_ARGS


@pytest.mark.parametrize("change", sorted(NOTICE_CHANGES))
def test_notice_names_change(change):
    """the notice exists and names each pending (or just delivered) change"""
    assert os.path.isfile(NOTICE), "pending changes need %s" % NOTICE
    notice = read(NOTICE)
    missing = [p for p in NOTICE_CHANGES[change] if not re.search(p, notice)]
    assert not missing, "%s: notice lacks %s" % (change, missing)


@pytest.mark.skipif(not NOTICE_CHANGES, reason="nothing pending")
def test_notice_has_heading():
    """the notice exists while a change is pending, and starts with a
    heading, so it stands apart from the generated notes below it"""
    assert read(NOTICE).startswith("## ")
