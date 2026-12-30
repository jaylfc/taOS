"""tsk-viqom5 item 1: _splice_taosmd_block must not cut or double a person's
file when the sentinel block is cut short (exactly one marker left).

The helper guards the both-markers-present case; with a single unpaired marker
it fell through to "append a whole new block", which duplicates the half-block
and can bury or double the person's own content. The unpaired case must leave
the person's file intact: never append a second block, never cut content.

The card points at "the to-do block next to it" as the existing unpaired-marker
handler to share; no such block exists in the repo at this base (verified by a
clean repo-wide marker search), so the safe behaviour is pinned here and the
absence is disclosed in the PR body.
"""

from tinyagentos.deployer import _splice_taosmd_block

BEGIN = "<!-- taosmd:rules-begin -->"
END = "<!-- taosmd:rules-end -->"


def test_only_begin_marker_keeps_the_file_intact_and_appends_nothing():
    """A file cut short after the begin marker: the person's content survives,
    no second block is appended, and no end marker is invented around it."""
    existing = (
        "# My Agent\n\nHand-written notes the person keeps.\n\n"
        f"{BEGIN}\nhalf-written rules that were never finished\n"
    )
    result = _splice_taosmd_block(existing, "fresh rules")
    # The person's own content must never be cut away.
    assert "Hand-written notes the person keeps." in result
    assert "# My Agent" in result
    # The half-block must not be doubled into a second managed block.
    assert result.count(BEGIN) <= 1, "an unpaired block must not gain a second begin marker"
    # No fresh block is appended on top of a cut-short one.
    assert "fresh rules" not in result, "must not append a new block over an unpaired marker"


def test_only_end_marker_keeps_the_file_intact_and_appends_nothing():
    """The mirror case: a file that lost its begin marker but still ends with
    the end marker. Same contract: intact, no second block, no duplicate."""
    existing = (
        "# My Agent\n\nNotes the person keeps.\n\n"
        "rules text with no begin marker above it\n"
        f"{END}\n"
    )
    result = _splice_taosmd_block(existing, "fresh rules")
    assert "Notes the person keeps." in result
    assert "# My Agent" in result
    assert result.count(END) <= 1, "an unpaired block must not gain a second end marker"
    assert "fresh rules" not in result, "must not append a new block over an unpaired marker"


def test_both_markers_still_replace_as_before():
    """Guard: the normal both-markers case is unchanged by the unpaired fix."""
    existing = (
        "# My Agent\n\nSome user content.\n\n"
        f"{BEGIN}\nold rules\n{END}\n\n"
        "User content below.\n"
    )
    result = _splice_taosmd_block(existing, "new rules")
    assert "Some user content." in result
    assert "User content below." in result
    assert "old rules" not in result
    assert "new rules" in result
    assert result.count(BEGIN) == 1
    assert result.count(END) == 1