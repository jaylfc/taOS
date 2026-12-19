"""Back from the desktop must not return to the lock screen.

tsk-ucux46, Jay on the handset: "the back button from home shouldnt take you
to the lock screen". Every successful unlock used to LEAVE /auth/login in the
session history behind /desktop: the PIN panel and the swipe unlock both
navigated with window.location.assign(), and the password form's 303 to the
destination adds a history entry of its own. Back from the desktop therefore
landed on the lock screen again, over a live session, showing a lock face at
someone who was already signed in.

The fix has three parts, and these tests EXECUTE each one under node against a
small DOM stand-in, in the spirit of tests/test_lock_screen_gestures.py: a
string assertion that "location.replace" appears in the source passes whether
or not the unlock path ever reaches it, and it cannot tell the two apart from
a script that navigates nowhere at all.

  (a) a successful PIN unlock and a successful swipe unlock call
      location.replace and never location.assign;
  (b) a back/forward pageshow with /auth/me 200 replaces to the next url;
  (c) the same pageshow with /auth/me 401 does not navigate -- signed out,
      the lock screen is the right face;
  (d) a normal load never calls /auth/me at all.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

from test_lock_screen_gestures import _balanced, _function
from tinyagentos.routes.auth import _LOCK_SCREEN_SCRIPT as LOCK_SCRIPT
from tinyagentos.routes.auth import _PIN_PANEL_SCRIPT as PIN_SCRIPT


def _pageshow_registration() -> str:
    """The `window.addEventListener("pageshow", ...)` statement, balanced."""
    head = 'window.addEventListener("pageshow",'
    assert head in LOCK_SCRIPT, (
        "the lock screen script no longer listens for pageshow, so a "
        "back/forward navigation back to the lock page goes unwatched"
    )
    start = LOCK_SCRIPT.index(head)
    return _balanced(LOCK_SCRIPT, start, "(", ")") + ";"


def _pageshow_handler_name() -> str:
    """The function the pageshow registration names, read off the source."""
    match = re.search(r'window\.addEventListener\("pageshow",\s*(\w+)\)', LOCK_SCRIPT)
    assert match, "the pageshow registration no longer names a handler function"
    return match.group(1)


def _swipe_source() -> str:
    """The real unlockNext() and swipeUnlock(), braces balanced."""
    return "\n".join([_function("unlockNext"), _function("swipeUnlock")])


def _pageshow_source() -> str:
    """The real pageshow guard and the registration that binds it."""
    return "\n".join([
        _function("unlockNext"),
        _function(_pageshow_handler_name()),
        _pageshow_registration(),
    ])


#: A DOM only as real as the PIN unlock's navigation needs, plus the driver.
#: Both location methods are recorded, so "replace was called" and "assign was
#: not called" are two separate facts, and a script that navigates by either
#: one is visible. The whole _PIN_PANEL_SCRIPT runs, not a slice of it: the
#: navigation is the last step of the real chain, from the fourth digit to the
#: server's answer to the URL the panel was rendered with.
_PIN_NAV_HARNESS = r"""
function makeEl(opts) {
  opts = opts || {};
  return {
    id: opts.id || null,
    _attrs: opts.attrs || {},
    _h: {},
    value: opts.value || "",
    children: opts.children || [],
    hidden: false,
    textContent: "",
    addEventListener: function (t, fn) { (this._h[t] = this._h[t] || []).push(fn); },
    setAttribute: function (k, v) { this._attrs[k] = v; },
    getAttribute: function (k) {
      return Object.prototype.hasOwnProperty.call(this._attrs, k) ? this._attrs[k] : null;
    },
    focus: function () {},
    fire: function (t, ev) { (this._h[t] || []).slice().forEach(function (fn) { fn(ev || {}); }); }
  };
}

var SCN = JSON.parse(process.env.PIN_NAV_SCENARIO || "{}");

var pinPanel = makeEl({
  id: "pin-panel",
  attrs: {
    "data-next": SCN.nextUrl || "/desktop",
    "data-username": "",
    "data-pin-length": "4"
  }
});
var input = makeEl({ id: "pin-input" });
var dots = makeEl({ id: "pin-dots", children: [makeEl({}), makeEl({}), makeEl({}), makeEl({})] });
var err = makeEl({ id: "pin-error" });
var els = {
  "pin-panel": pinPanel,
  "pin-input": input,
  "pin-dots": dots,
  "pin-error": err,
  "pin-submit": null,
  "use-password": makeEl({ id: "use-password" }),
  "use-pin": makeEl({ id: "use-pin" }),
  "pw-panel": makeEl({ id: "pw-panel" })
};

var document = {
  getElementById: function (id) { return els[id] || null; },
  readyState: "complete",
  addEventListener: function () {},
  querySelector: function () { return null; }
};

var nav = { assign: [], replace: [] };
var window = {
  taosOSK: null,
  location: {
    assign: function (u) { nav.assign.push(u); },
    replace: function (u) { nav.replace.push(u); }
  }
};

var posts = 0;
global.fetch = function (url) {
  posts += 1;
  return Promise.resolve({
    status: 200,
    json: function () { return Promise.resolve({ ok: true }); }
  });
};

__PIN_SCRIPT__

// Type a full PIN: with data-pin-length="4" the fourth digit submits by
// itself, exactly as the keypad on the glass does.
for (var d = 1; d <= 4; d++) {
  input.value += String(d);
  input.fire("input", {});
}

// The navigation happens in a promise continuation, so the verdict is written
// one macrotask later, after every microtask the unlock queued has run.
setTimeout(function () {
  process.stdout.write(JSON.stringify({
    posts: posts,
    assign: nav.assign,
    replace: nav.replace,
    err: err.textContent
  }));
}, 0);
"""


#: The same stand-in for the lock screen script's two navigation sites: the
#: swipe unlock, and the pageshow guard that watches for the lock page coming
#: back from a back/forward navigation. The extracted sources close over the
#: closure variables declared here (swipeBusy, openPasswordSheet, unlockNext)
#: exactly as they close over them inside init().
_LOCK_NAV_HARNESS = r"""
var SCN = JSON.parse(process.env.LOCK_NAV_SCENARIO || "{}");

var nav = { assign: [], replace: [] };
var window = {
  _h: {},
  addEventListener: function (t, fn) { (this._h[t] = this._h[t] || []).push(fn); },
  location: {
    assign: function (u) { nav.assign.push(u); },
    replace: function (u) { nav.replace.push(u); }
  }
};

var document = {
  querySelector: function (sel) {
    if (sel === '#pw-panel input[name="next"]') return { value: SCN.nextValue || "/desktop" };
    return null;
  }
};

// What the Navigation Timing API says about THIS show: "navigate" for a fresh
// load, "back_forward" when history brought the page back.
var navEntries = SCN.navType === null ? [] : [{ type: SCN.navType || "navigate" }];
var performance = {
  getEntriesByType: function (t) { return t === "navigation" ? navEntries : []; }
};

var fetches = [];
global.fetch = function (url, opts) {
  fetches.push({ url: url, credentials: opts ? opts.credentials : null });
  if (SCN.fetchFail) return Promise.reject(new Error("offline"));
  var ok = SCN.fetchOk !== false;
  return Promise.resolve({ ok: ok, status: ok ? 200 : 401 });
};

// swipeUnlock latches on swipeBusy and falls back to the password sheet when
// the server refuses its swipe. On a success the sheet must never open, and
// `sheets` records it if it does.
var swipeBusy = false;
var sheets = 0;
function openPasswordSheet() { sheets += 1; }

__LOCK_SOURCE__

if (SCN.mode === "swipe") {
  swipeUnlock();
} else {
  var shown = window._h["pageshow"] || [];
  shown.forEach(function (fn) { fn({ persisted: !!SCN.persisted }); });
}

// Every fetch answer and every navigation is a promise continuation, so the
// verdict is written one macrotask later, after the microtasks have drained.
setTimeout(function () {
  process.stdout.write(JSON.stringify({
    fetches: fetches,
    assign: nav.assign,
    replace: nav.replace,
    sheets: sheets,
    pageshowHandlers: (window._h["pageshow"] || []).length
  }));
}, 0);
"""


def _run_node(script: str, env_key: str, scenario: dict) -> dict:
    node = shutil.which("node")
    if node is None:  # pragma: no cover - depends on the runner image
        # FAIL, do not skip, for the reason tests/test_lock_screen_gestures.py
        # gives: a suite that can quietly evaporate is indistinguishable from
        # one that ran and found no defect.
        pytest.fail(
            "node is required to execute the lock screen scripts, and was not "
            "found on PATH. These tests cannot be skipped: skipping them would "
            "report green while proving nothing about where an unlock navigates."
        )
    done = subprocess.run(
        [node, "-e", script],
        env={**os.environ, env_key: json.dumps(scenario)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 0, f"node failed:\n{done.stderr}"
    return json.loads(done.stdout)


def _run_pin_nav(scenario: dict) -> dict:
    script = _PIN_NAV_HARNESS.replace("__PIN_SCRIPT__", PIN_SCRIPT)
    return _run_node(script, "PIN_NAV_SCENARIO", scenario)


def _run_lock_nav(scenario: dict, source: str) -> dict:
    script = _LOCK_NAV_HARNESS.replace("__LOCK_SOURCE__", source)
    return _run_node(script, "LOCK_NAV_SCENARIO", scenario)


class TestUnlockReplacesTheLockPage:
    """(a) A successful unlock must REPLACE the lock page, not append to it.

    assign() pushes the destination on top of /auth/login, so the lock page
    stays one Back press away from the desktop. replace() swaps the lock page
    out. Both methods are recorded here: asserting only that replace was
    called would pass for a script that calls both, and asserting only that
    assign was not would pass for a script that navigates nowhere at all. The
    fetch count is the third fact: the unlock really ran.
    """

    def test_successful_swipe_unlock_replaces_to_next_and_never_appends(self):
        res = _run_lock_nav(
            {"mode": "swipe", "fetchOk": True, "nextValue": "/desktop?view=home"},
            _swipe_source(),
        )
        assert [f["url"] for f in res["fetches"]] == ["/auth/swipe-unlock"]
        assert res["sheets"] == 0
        assert res["assign"] == []
        assert res["replace"] == ["/desktop?view=home"]

    def test_successful_pin_unlock_replaces_to_next_and_never_appends(self):
        res = _run_pin_nav({"nextUrl": "/desktop?view=home"})
        assert res["posts"] == 1
        assert res["err"] == ""
        assert res["assign"] == []
        assert res["replace"] == ["/desktop?view=home"]


class TestBackFromTheDesktop:
    """(b), (c) and (d): the pageshow guard on the lock page itself.

    The password path cannot navigate with replace() at submit time: the form
    POSTs to /auth/login and the server answers 303 to the destination, which
    adds a history entry like any redirect. So the lock page watches for the
    other direction: when a back/forward navigation brings it back into view,
    it asks the server whether the session still signs in and, if so, REPLACES
    its own history entry with the destination. When signed out, or the server
    cannot be reached, the lock screen is the correct face and stays up. A
    normal load is none of these and must not ask at all.
    """

    def test_bfcache_show_with_a_live_session_replaces_to_next(self):
        res = _run_lock_nav(
            {"mode": "pageshow", "persisted": True, "fetchOk": True},
            _pageshow_source(),
        )
        # The registration ran: a pageshow handler is actually bound.
        assert res["pageshowHandlers"] == 1
        assert [f["url"] for f in res["fetches"]] == ["/auth/me"]
        assert res["fetches"][0]["credentials"] == "same-origin"
        assert res["assign"] == []
        assert res["replace"] == ["/desktop"]

    def test_a_back_forward_navigation_entry_also_triggers_the_check(self):
        res = _run_lock_nav(
            {"mode": "pageshow", "persisted": False, "navType": "back_forward",
             "fetchOk": True},
            _pageshow_source(),
        )
        assert [f["url"] for f in res["fetches"]] == ["/auth/me"]
        assert res["assign"] == []
        assert res["replace"] == ["/desktop"]

    def test_signed_out_back_show_keeps_the_lock_screen(self):
        res = _run_lock_nav(
            {"mode": "pageshow", "persisted": True, "fetchOk": False},
            _pageshow_source(),
        )
        assert [f["url"] for f in res["fetches"]] == ["/auth/me"]
        assert res["assign"] == []
        assert res["replace"] == []

    def test_unreachable_server_on_back_show_keeps_the_lock_screen(self):
        res = _run_lock_nav(
            {"mode": "pageshow", "persisted": True, "fetchFail": True},
            _pageshow_source(),
        )
        assert res["assign"] == []
        assert res["replace"] == []

    def test_a_normal_load_never_asks_auth_me(self):
        res = _run_lock_nav(
            {"mode": "pageshow", "persisted": False, "navType": "navigate"},
            _pageshow_source(),
        )
        assert res["fetches"] == []
        assert res["assign"] == []
        assert res["replace"] == []