"""tests for the release notice (#44): while .github/release-notice.md
exists, every release made by tag_and_release.yaml starts with it, and it
names each breaking change still to be delivered or just delivered

A change PR (#43, #20) turns its "Upcoming" entry into a "Delivered in this
release" entry; once that release ships, the entry is removed from the
notice and from NOTICE_CHANGES below. The notice is deleted when
NOTICE_CHANGES is empty, and then the workflow test is skipped.
"""

import os
import re

import pytest

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTICE = os.path.join(REPO_DIR, ".github", "release-notice.md")
WORKFLOW = os.path.join(REPO_DIR, ".github", "workflows", "tag_and_release.yaml")

# each change the notice must name: a description and the patterns that
# must all appear in the notice
NOTICE_CHANGES = {
    "minimum Python becomes 3.11 (#43)": [r"Python", r"\b3\.11\b", r"#43\b"],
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

needs_notice = pytest.mark.skipif(
    not os.path.isfile(NOTICE), reason="no release notice: nothing pending"
)


def read(path):
    """the text of a file in the repo"""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


@needs_notice
def test_release_workflow_uses_notice():
    """the step that creates the release passes the notice as its notes"""
    workflow = read(WORKFLOW)
    assert ".github/release-notice.md" in workflow
    assert "--notes-file" in workflow
    # the generated notes stay, below the notice
    assert "--generate-notes" in workflow


def test_release_workflow_works_without_notice():
    """the notice is only passed when the file exists, so deleting it
    once nothing is pending does not break releases"""
    workflow = read(WORKFLOW)
    assert re.search(r"\[ -f \.github/release-notice\.md \]", workflow)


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
