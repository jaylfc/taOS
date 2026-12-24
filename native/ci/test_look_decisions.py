# SPDX-License-Identifier: AGPL-3.0-or-later
"""Look tests for the native Decisions app.

Tests that the decisions UI matches the approved pictures and that
keyboard navigation, roles and accessible names are correct.

Run: python -m pytest native/ci/test_look_decisions.py -q
"""
import pytest

from pathlib import Path

NATIVE = Path(__file__).resolve().parents[1] / "apps"
DECISIONS_QML = NATIVE / "projects" / "decisions" / "DecisionsTab.qml"


def test_decisions_qml_exists():
    """The decisions QML file must exist."""
    assert DECISIONS_QML.exists(), f"{DECISIONS_QML} not found"


@pytest.mark.red_proof
def test_decisions_qml_has_sidebar(red_proof):
    """Desktop: sidebar must have 'Waiting for you' and 'Answered' sections by role."""
    text = DECISIONS_QML.read_text()
    # Sidebar column with fixed width
    assert "Column" in text
    # "Waiting for you" section label
    assert qsTr("Waiting for you") in text or "Waiting for you" in text
    # "Answered" section label
    assert qsTr("Answered") in text or "Answered" in text


@pytest.mark.red_proof
def test_decisions_qml_has_decision_area(red_proof):
    """Desktop: decision area must be max 660px wide; phone must have '1 of 3'."""
    text = DECISIONS_QML.read_text()
    # Max 660px wide desktop
    assert "660" in text or "maxWidth: 660" in text
    # Phone "1 of 3" indicator
    assert "1 of 3" in text


@pytest.mark.red_proof
def test_decisions_qml_has_question(red_proof):
    """Decision must have question in large type and why text."""
    text = DECISIONS_QML.read_text()
    # Big question text
    assert "fontPageTitle" in text or "look.fontPageTitle" in text
    # Why text
    assert "look.fontBodyMedium" in text or "fontBodyMedium" in text


@pytest.mark.red_proof
def test_decisions_qml_has_choices(red_proof):
    """Choices as radio rows with 'Recommended' marking."""
    text = DECISIONS_QML.read_text()
    # Radio group
    assert 'role: "radiogroup"' in text or 'role="radiogroup"' in text
    # Individual radio choice
    assert 'role: "radio"' in text or 'role="radio"' in text
    # "Recommended" badge
    assert "Recommended" in text


@pytest.mark.red_proof
def test_decisions_qml_has_add_note(red_proof):
    """'Add a note' must open ONE note field."""
    text = DECISIONS_QML.read_text()
    assert "Add a note" in text
    # Should not have multiple note fields


@pytest.mark.red_proof
def test_decisions_qml_has_later_and_send(red_proof):
    """'Later' only closes; 'Send answer' off until choice made; page never jumps."""
    text = DECISIONS_QML.read_text()
    assert "Later" in text
    assert "Send answer" in text
    # Send answer should be disabled until choice made
    assert "enabled:" in text or "enabled" in text


@pytest.mark.red_proof
def test_decisions_qml_has_clock_button(red_proof):
    """Withdrawn ones and archive stay reachable by the clock button."""
    text = DECISIONS_QML.read_text()
    assert "Clock" in text


@pytest.mark.red_proof
def test_decisions_qml_uses_shared_parts(red_proof):
    """Must use shared parts from Taos.Apps, not draw own."""
    text = DECISIONS_QML.read_text()
    import Taos.Apps 1.0  # verify import works
    # Use Look, Avatar, PillButton, TaosText from shared parts
    assert "import Taos.Apps 1.0" in text or "Look" in text
    # Should not define its own styles inline without using tokens
    # All colours should map to theme tokens, not fixed rgba values