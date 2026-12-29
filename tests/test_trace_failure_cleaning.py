"""``clean_text`` for the failures grouping (#5005 part 2): the varying
parts of a failure message (numbers, ids, paths, times, addresses) are
replaced by placeholders so the same failure groups together.

Split out of ``test_trace_failures.py`` (the route and grouping tests) so
both files stay under the file-size gate; these are the fixture-free unit
tests for the cleaning itself.
"""
from __future__ import annotations

import pytest

from tinyagentos.trace_failures import clean_text


@pytest.mark.parametrize("raw,want", [
    ("connect to 10.0.0.5:8080 timed out after 3000 ms", "connect to <addr> timed out after <n> ms"),
    ("connect to 192.168.1.20:9000 timed out after 12 ms", "connect to <addr> timed out after <n> ms"),
    ("connect to 10.0.0.3:80 timed out", "connect to <addr> timed out"),
    ("open /home/ann/notes.txt failed", "open <path> failed"),
    ("open /var/log/taos/agent.log failed", "open <path> failed"),
    ("job 5f0c1d2e-9a4b-4c8d-8e7f-0123456789ab died", "job <id> died"),
    ("job 0123456789abcdef0123456789abcdef died", "job <id> died"),
    ("at 2026-11-03T10:20:30Z nothing worked", "at <time> nothing worked"),
    ("at 10:20:30 nothing worked", "at <time> nothing worked"),
    ("on 2026-11-03 nothing worked", "on <time> nothing worked"),
    ("mail to ann@example.com bounced", "mail to <addr> bounced"),
    ("GET https://api.example.com/v1/models 502", "GET <addr> <n>"),
    ("plain words stay", "plain words stay"),
])
def test_clean_text_replaces_only_the_varying_parts(raw, want):
    assert clean_text(raw) == want


def test_full_ipv6_with_time_like_groups_is_one_address():
    assert clean_text("connect to 2001:db8:0:12:34:0:0:1 failed") == "connect to <addr> failed"
    assert clean_text("connect to 2001:db8:0:ab:cd:0:0:2 failed") == "connect to <addr> failed"
    # ...while a bare time stays a time
    assert clean_text("ran at 10:20:30 today") == "ran at <time> today"


def test_email_cleaning_is_not_quadratic_on_dotted_text():
    import time

    text = ("a." * 24000) + " user@example.com failed"
    start = time.monotonic()
    out = clean_text(text)
    assert time.monotonic() - start < 2.0
    assert "<addr>" in out


def test_email_cleaning_does_not_skip_an_address_at_a_window_edge():
    """Two addresses in one long token: bounding the work must not skip the
    second address — an unreplaced address splits the group."""
    text = "a@b.co," + "x" * 312 + ",c@d.co"
    assert clean_text(text) == "<addr>," + "x" * 312 + ",<addr>"


def test_bare_at_dotted_name_is_not_an_address():
    assert clean_text("unsupported decorator @pkg.first") == "unsupported decorator @pkg.first"
    assert clean_text("unsupported decorator @pkg.second") == "unsupported decorator @pkg.second"
    assert clean_text("unsupported decorator @pkg.first") != clean_text(
        "unsupported decorator @pkg.second")


@pytest.mark.parametrize("raw,want", [
    ("mail to müller@example.com bounced", "mail to <addr> bounced"),
    ("mail to jörg@example.com bounced", "mail to <addr> bounced"),
    ("mail to ann@bücher.de bounced", "mail to <addr> bounced"),
])
def test_unicode_addresses_are_replaced_wholly(raw, want):
    assert clean_text(raw) == want
