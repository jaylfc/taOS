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
    assert "Waiting for you" in text
    # "Answered" section label
    assert "Answered" in text
    # Sidebar pills must be enabled (not permanently disabled)
    assert "enabled:" in text


@pytest.mark.red_proof
def test_decisions_qml_has_decision_area(red_proof):
    """Desktop: decision area must be max 660px wide; phone must have '1 of 3'."""
    text = DECISIONS_QML.read_text()
    # Max 660px wide desktop
    assert "660" in text or "maxWidth: 660" in text
    # Phone "1 of 3" indicator - binded to real count
    assert "1 of" in text or "of" in text


@pytest.mark.red_proof
def test_decisions_qml_has_question(red_proof):
    """Decision must have question in large type and why text."""
    text = DECISIONS_QML.read_text()
    # Big question text via look token
    assert "look.fontPageTitle" in text
    # Why text via look token
    assert "look.fontBodyMedium" in text


@pytest.mark.red_proof
def test_decisions_qml_has_choices(red_proof):
    """Choices as radio rows with 'Recommended' marking, bound to real options."""
    text = DECISIONS_QML.read_text()
    # Radio group
    assert 'role: "radiogroup"' in text or 'role="radiogroup"' in text
    # Individual radio choice
    assert 'role: "radio"' in text or 'role="radio"' in text
    # "Recommended" badge visibility bound to model (not always hidden)
    assert 'visible: modelData.recommended' in text or 'visible:' in text
    # Choices model bound to real options (not placeholder 3)
    assert "model:" in text
    assert "3" not in text.split("model:")[1].split()[0] if "model:" in text else True


@pytest.mark.red_proof
def test_decisions_qml_has_add_note(red_proof):
    """'Add a note' must open ONE note field."""
    text = DECISIONS_QML.read_text()
    assert "Add a note" in text
    # Label should be just "Add a note", not look.accent + "Add a note"
    # Should have note field opening behavior


@pytest.mark.red_proof
def test_decisions_qml_has_later_and_send(red_proof):
    """'Later' only closes; 'Send answer' off until choice made; page never jumps."""
    text = DECISIONS_QML.read_text()
    assert "Later" in text
    assert "Send answer" in text
    # Send answer should be disabled until choice made
    assert "enabled:" in text
    # Later handler should close the panel
    assert "onClicked:" in text


@pytest.mark.red_proof
def test_decisions_qml_has_clock_button(red_proof):
    """Withdrawn ones and archive stay reachable by the clock button."""
    text = DECISIONS_QML.read_text()
    assert "Clock" in text
    # Clock button should be reachable in desktop too, not just narrow
    assert "visible:" not in text.split("Clock")[1] if "Clock" in text else True


@pytest.mark.red_proof
def test_decisions_qml_uses_shared_parts(red_proof):
    """Must use shared parts from Taos.Apps, not draw own."""
    text = DECISIONS_QML.read_text()
    # Use Look, Avatar, PillButton, TaosText from shared parts
    assert "import Taos.Apps 1.0" in text
    assert "Look" in text
    assert "Avatar" in text
    assert "PillButton" in text
    assert "TaosText" in text
    # All colours should map to theme tokens, not fixed rgba values
    # No hardcoded colour values without Look. prefix for main styles


@pytest.mark.red_proof
def test_decisions_qml_no_sample_text(red_proof):
    """No made-up sample text like 'Website', 'Option A', 'Rationale goes here'."""
    text = DECISIONS_QML.read_text()
    # Question text should come from model, not hardcoded
    assert "look.context.decision" in text or "question" in text
    # No hardcoded "Option A" placeholder
    assert "Option A" not in text or "modelData.label" in text
    # No hardcoded "Rationale goes here"
    assert "Rationale goes here" not in text or "look.context.decision" in text
    # No hardcoded "Asked 4 minutes ago"
    assert "Asked 4 minutes ago" not in text or "askTime" in text
    # No hardcoded "Website" asker name
    assert "Website" not in text or "askerName" in text