// SPDX-License-Identifier: AGPL-3.0-or-later
// QML tests of the taOS phone lock screen against a stub authenticator and a stub controller
// (stub_server.py on 127.0.0.1:17969). Run by run-lock-tests.sh. Refusing and malformed cases come first.
import QtQuick
import QtTest
import "../../lock/mobile/org.taos.mobileshell/contents/lockscreen"

TestCase {
    id: tc
    name: "PhoneLock"
    width: 540; height: 1200
    visible: true
    when: windowShown

    readonly property string stub: "http://127.0.0.1:17969"

    Component { id: lockComp; LockScreen { width: 540; height: 1200 } }
    Component {
        id: authComp
        QtObject {
            signal succeeded()
            signal failed(int kind)
            property string infoMessage: ""
            property string errorMessage: ""
            property var calls: []
            function startAuthenticating() { calls.push(["start"]) }
            function respond(p) { calls.push(["respond", String(p)]) }
            function responds() { var r = []; for (var i = 0; i < calls.length; i++) if (calls[i][0] === "respond") r.push(calls[i][1]); return r }
        }
    }

    // ---- helpers --------------------------------------------------------------------------------------
    function ctl(path) {
        var x = new XMLHttpRequest()
        x.open("GET", stub + path, false)
        x.send()
        return x.responseText
    }
    function mode(route, m) { ctl("/__mode?route=" + route + "&mode=" + m) }
    function reset() { ctl("/__reset") }
    function log() { return JSON.parse(ctl("/__log")) }
    function make(props, fetch) {
        var a = createTemporaryObject(authComp, tc)
        var p = {dataBase: stub, auth: a, quitOnUnlock: false, tickClock: false, fetchTimeoutMs: 400, autoFetch: fetch === undefined ? false : fetch}
        for (var k in props) p[k] = props[k]
        var l = createTemporaryObject(lockComp, tc, p)
        verify(l !== null, "lock screen created")
        return l
    }
    function byName(parent, name) {
        var out = []
        function walk(it) {
            if (it.objectName === name) out.push(it)
            var kids = it.children
            for (var i = 0; i < kids.length; i++) walk(kids[i])
        }
        walk(parent)
        return out
    }
    function one(parent, name) { var r = byName(parent, name); verify(r.length >= 1, "found " + name); return r[0] }
    function cards(l) { return byName(l, "agent-card").length }
    function press(l, digits) { for (var i = 0; i < digits.length; i++) mouseClick(one(l, "key-" + digits[i])) }
    function drag(l, x0, y0, x1, y1) {
        mousePress(l, x0, y0)
        var n = 8
        for (var i = 1; i <= n; i++) mouseMove(l, x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, 10, Qt.LeftButton)
        mouseRelease(l, x1, y1)
    }
    function barPoint(l) { var b = one(l, "unlock-bar"); return b.mapToItem(l, b.width / 2, b.height / 2) }
    function feedPoint(l) { var f = one(l, "feed"); return f.mapToItem(l, f.width / 2, 30) }

    function init() { reset() }

    // ---- weather: refusing and malformed first ----------------------------------------------------------
    function test_weather_500_with_a_plausible_body_stays_hidden() {
        mode("weather", "500body")
        var l = make({}); l.refreshWeather()
        wait(500)
        compare(l.weather, null)
        compare(one(l, "weather").visible, false)
    }
    function test_weather_timeout_stays_hidden() {
        mode("weather", "timeout")
        var l = make({}); l.refreshWeather()
        wait(900)
        compare(l.weather, null)
        compare(one(l, "weather").visible, false)
    }
    function test_weather_garbage_and_missing_temperature_stay_hidden() {
        mode("weather", "garbage")
        var l = make({}); l.refreshWeather(); wait(400)
        compare(one(l, "weather").visible, false)
        mode("weather", "empty"); l.refreshWeather(); wait(400)
        compare(one(l, "weather").visible, false)
    }
    function test_weather_hides_again_when_a_later_refresh_fails() {
        var l = make({}); l.refreshWeather()
        tryCompare(one(l, "weather"), "visible", true, 2000)
        mode("weather", "500")
        l.refreshWeather()
        tryCompare(one(l, "weather"), "visible", false, 2000)
    }
    function test_weather_fixture_is_shown() {
        var l = make({}); l.refreshWeather()
        tryCompare(one(l, "weather"), "visible", true, 2000)
        compare(one(l, "weather-temp").text, "10°")
        compare(one(l, "weather-label").text, "Partly cloudy")
        compare(one(l, "weather-sub").text, "H:11° L:8° · 6 mph · Liverpool")
    }

    // ---- agents -------------------------------------------------------------------------------------------------
    function test_agents_refused_or_malformed_show_no_cards() {
        mode("widgets", "403")
        var l = make({}); l.refreshAgents(); wait(400)
        compare(cards(l), 0)
        mode("widgets", "empty"); l.refreshAgents(); wait(400)
        compare(cards(l), 0)
        mode("widgets", "garbage"); l.refreshAgents(); wait(400)
        compare(cards(l), 0)
    }
    function test_agents_cards_render_from_the_fixture() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        compare(byName(l, "agent-name")[0].text, "taOS Agent")
        compare(byName(l, "agent-status")[0].text, "Idle")
        compare(byName(l, "agent-name")[1].text, "dave")
        compare(byName(l, "agent-status")[1].text, "Stopped")
        compare(byName(l, "agent-name")[2].text, "Mia Chen")
        compare(byName(l, "agent-mic").length, 3)
    }
    function test_server_text_is_never_read_as_markup() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        var names = byName(l, "agent-name")
        for (var i = 0; i < names.length; i++) compare(names[i].textFormat, Text.PlainText)
    }

    // ---- the unlock path ----------------------------------------------------------------------------------------
    function test_failed_fetches_never_block_the_keypad() {
        var routes = ["widgets", "weather", "notifications", "stats", "torch"]
        for (var i = 0; i < routes.length; i++) mode(routes[i], "500")
        var l = make({}, true)
        wait(500)
        var p = barPoint(l)
        mouseClick(l, p.x, p.y)
        compare(l.keypadOpen, true)
        press(l, "4826")
        mouseClick(one(l, "key-submit"))
        compare(l.auth.responds().length, 1)
        compare(l.auth.responds()[0], "4826")
    }
    function test_wrong_pin_calls_the_authenticator_shows_the_error_and_does_not_unlock() {
        var l = make({})
        l.openKeypad()
        press(l, "1234")
        mouseClick(one(l, "key-submit"))
        compare(l.auth.responds().length, 1)
        compare(l.auth.responds()[0], "1234")
        compare(l.unlocked, false)
        l.auth.failed(0)
        compare(one(l, "pin-message").text, "Wrong PIN. Try again.")
        compare(l.keypadOpen, true)
        compare(l.unlocked, false)
        compare(one(l, "keypad").pin, "")
        var starts = 0
        for (var i = 0; i < l.auth.calls.length; i++) if (l.auth.calls[i][0] === "start") starts++
        verify(starts >= 2, "a new authentication round was started after the failure")
    }
    function test_a_noninteractive_failure_is_not_a_wrong_pin() {
        var l = make({})
        l.openKeypad(); press(l, "12"); mouseClick(one(l, "key-submit"))
        l.auth.failed(1)
        compare(l.pinMessage, "")
        compare(l.unlocked, false)
    }
    function test_only_the_authenticator_success_path_unlocks() {
        var l = make({}, true)
        wait(300)
        compare(l.unlocked, false)
        var p = barPoint(l)
        mouseClick(l, p.x, p.y)                       // tap the bar
        compare(l.unlocked, false)
        drag(l, p.x, p.y, p.x, p.y - 400)             // swipe
        compare(l.unlocked, false)
        press(l, "9999"); mouseClick(one(l, "key-submit"))
        compare(l.unlocked, false)
        compare(l.auth.responds()[0], "9999")
        l.auth.succeeded()
        compare(l.unlocked, true)
    }
    function test_empty_pin_is_not_sent() {
        var l = make({})
        l.openKeypad()
        mouseClick(one(l, "key-submit"))
        compare(l.auth.responds().length, 0)
    }
    function test_delete_and_cancel() {
        var l = make({})
        l.openKeypad(); press(l, "123")
        mouseClick(one(l, "key-delete"))
        compare(one(l, "keypad").pin, "12")
        mouseClick(one(l, "key-cancel"))
        compare(l.keypadOpen, false)
        compare(l.auth.responds().length, 0)
    }

    // ---- the PIN never outlives an attempt; one respond() per attempt; only success unlocks -------------------------
    function submitted(l, digits) {          // open, type, tap Unlock: the attempt is now in flight
        l.openKeypad(); press(l, digits); mouseClick(one(l, "key-submit"))
        compare(l.authBusy, true)
    }
    function test_pin_is_cleared_from_the_pad_when_it_is_handed_to_respond() {
        var l = make({})
        submitted(l, "4826")
        compare(l.auth.responds()[0], "4826")
        compare(one(l, "keypad").pin, "")
        compare(l.authBusy, true)
    }
    function test_pin_is_cleared_when_the_authenticator_succeeds() {
        var l = make({})
        submitted(l, "4826")
        one(l, "keypad").pin = "7777"             // whatever is on the pad at the moment of success
        l.auth.succeeded()
        compare(one(l, "keypad").pin, "")
        compare(l.authBusy, false)
        compare(l.unlocked, true)
    }
    function test_pin_is_cleared_when_the_authenticator_fails() {
        var l = make({})
        submitted(l, "4826")
        one(l, "keypad").pin = "7777"
        l.auth.failed(0)
        compare(one(l, "keypad").pin, "")
        compare(l.authBusy, false)
    }
    function test_pin_is_cleared_when_the_keypad_is_cancelled() {
        var l = make({})
        l.openKeypad(); press(l, "4826")
        compare(one(l, "keypad").pin, "4826")
        mouseClick(one(l, "key-cancel"))
        compare(one(l, "keypad").pin, "")
        compare(l.keypadOpen, false)
    }
    function test_pin_is_cleared_and_the_keypad_closed_when_the_greeter_hides() {
        var l = make({})
        submitted(l, "4826")
        one(l, "keypad").pin = "7777"
        l.visible = false
        compare(one(l, "keypad").pin, "")
        compare(l.keypadOpen, false)
        compare(l.authBusy, false)
        compare(l.unlocked, false)
        l.visible = true
        l.openKeypad(); press(l, "12")           // a fresh attempt works after the reset
        compare(one(l, "keypad").pin, "12")
    }
    function test_pin_is_cleared_and_the_keypad_closed_when_the_app_leaves_active() {
        var l = make({})
        l.appState = Qt.ApplicationActive
        l.openKeypad(); press(l, "4826")
        compare(one(l, "keypad").pin, "4826")
        l.appState = Qt.ApplicationInactive
        compare(one(l, "keypad").pin, "")
        compare(l.keypadOpen, false)
        compare(l.authBusy, false)
        compare(l.unlocked, false)
    }
    function test_a_second_unlock_tap_while_busy_does_not_call_respond_again() {
        var l = make({})
        l.openKeypad(); press(l, "4826")
        mouseClick(one(l, "key-submit"))
        mouseClick(one(l, "key-submit"))
        compare(l.auth.responds().length, 1)
        l.submitPin("4826")                       // and the root guard on its own, past the pad's
        l.submitPin("4826")
        compare(l.auth.responds().length, 1)
        l.auth.failed(0)                          // control: once the attempt ends a new one is accepted
        l.submitPin("1111")
        compare(l.auth.responds().length, 2)
        compare(l.auth.responds()[1], "1111")
    }
    function test_nothing_but_succeeded_unlocks_failed_wrong_pin() {
        var l = make({}); l.openKeypad(); l.auth.failed(0)
        compare(l.unlocked, false)
        l.auth.succeeded(); compare(l.unlocked, true)       // control: the stub is live
    }
    function test_nothing_but_succeeded_unlocks_failed_other_kinds() {
        var l = make({}); l.openKeypad()
        l.auth.failed(1); compare(l.unlocked, false)
        l.auth.failed(2); compare(l.unlocked, false)
        l.auth.failed(7); compare(l.unlocked, false)
        l.auth.succeeded(); compare(l.unlocked, true)
    }
    function test_nothing_but_succeeded_unlocks_message_changes() {
        var l = make({}); l.openKeypad()
        l.auth.errorMessage = "Authentication error"; compare(l.unlocked, false)
        l.auth.infoMessage = "Place your finger on the reader"; compare(l.unlocked, false)
        l.auth.succeeded(); compare(l.unlocked, true)
    }
    function test_nothing_but_succeeded_unlocks_failed_data_fetches() {
        var routes = ["widgets", "weather", "notifications", "stats", "torch"]
        var modes = ["500", "500body", "garbage", "timeout"]
        var l = make({})
        for (var m = 0; m < modes.length; m++) {
            for (var i = 0; i < routes.length; i++) mode(routes[i], modes[m])
            l.currentView = "stats"
            l.refreshAll(); wait(modes[m] === "timeout" ? 700 : 300)
            compare(l.unlocked, false)
        }
        verify(log().length >= 5, "the stub was reached")
        l.auth.succeeded(); compare(l.unlocked, true)
    }

    // ---- gestures (latched where the touch STARTS) ----------------------------------------------------------------
    function test_gesture_long_drag_that_starts_in_the_feed_does_not_open_the_keypad() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        var f = feedPoint(l)
        drag(l, f.x, f.y, f.x, f.y - 500)
        compare(l.keypadOpen, false)
    }
    function test_gesture_drag_from_the_feed_that_ends_on_the_bar_does_not_open_the_keypad() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        var f = feedPoint(l)
        var b = barPoint(l)
        // start in the feed, end lower and out of the feed (a drag that is not upward is not an unlock either)
        drag(l, f.x, f.y, f.x, f.y + 5)
        compare(l.keypadOpen, false)
        // an upward drag that starts in the feed and ends above the feed
        drag(l, f.x, f.y + 40, f.x, 20)
        compare(l.keypadOpen, false)
    }
    function test_gesture_swipe_up_from_the_bar_opens_the_keypad() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        var b = barPoint(l)
        // ends inside the feed: where it ENDS must not matter
        drag(l, b.x, b.y, b.x, feedPoint(l).y + 10)
        compare(l.keypadOpen, true)
    }
    function test_gesture_tap_on_the_bar_opens_the_keypad() {
        var l = make({})
        var b = barPoint(l)
        mouseClick(l, b.x, b.y)
        compare(l.keypadOpen, true)
    }
    function test_gesture_short_or_sideways_drags_do_not_open_the_keypad() {
        var l = make({})
        var b = barPoint(l)
        drag(l, b.x, b.y, b.x, b.y - 40)
        compare(l.keypadOpen, false)
        drag(l, b.x - 100, b.y, b.x + 100, b.y - 120)
        compare(l.keypadOpen, false)
    }
    function test_gesture_from_empty_screen_below_the_cards_opens_it_like_the_web() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        var f = one(l, "feed")
        var y0 = f.mapToItem(l, 0, f.height).y + 60
        drag(l, 270, y0, 270, y0 - 300)
        compare(l.keypadOpen, true)
    }
    function test_gesture_touch_events_are_latched_at_the_start_too() {
        var l = make({}); l.refreshAgents()
        tryVerify(function () { return cards(l) === 3 }, 2000)
        var f = feedPoint(l)
        var t = touchEvent(l)
        t.press(0, l, f.x, f.y).commit()
        for (var i = 1; i <= 8; i++) { t.move(0, l, f.x, f.y - 60 * i).commit() }
        t.release(0, l, f.x, f.y - 480).commit()
        compare(l.keypadOpen, false)
        var b = barPoint(l)
        t = touchEvent(l)
        t.press(0, l, b.x, b.y).commit()
        for (i = 1; i <= 8; i++) { t.move(0, l, b.x, b.y - 40 * i).commit() }
        t.release(0, l, b.x, b.y - 320).commit()
        compare(l.keypadOpen, true)
    }

    // ---- torch --------------------------------------------------------------------------------------------------------
    function test_torch_is_inert_when_the_route_has_none() {
        mode("torch", "404")
        var l = make({}); l.refreshTorch(); wait(400)
        compare(l.torchAvailable, false)
        mouseClick(one(l, "torch"))
        var posts = log().filter(function (e) { return e.method === "POST" })
        compare(posts.length, 0)
    }
    function test_torch_posts_with_the_console_header_and_follows_the_readback() {
        var l = make({}); l.refreshTorch()
        tryCompare(l, "torchAvailable", true, 2000)
        mouseClick(one(l, "torch"))
        tryCompare(l, "torchOn", true, 2000)
        var posts = log().filter(function (e) { return e.method === "POST" })
        compare(posts.length, 1)
        compare(posts[0].path, "/auth/lock-torch")
        compare(JSON.parse(posts[0].body).on, true)
        verify(posts[0].console.length > 0)
        mouseClick(one(l, "torch"))
        tryCompare(l, "torchOn", false, 2000)
    }

    // ---- what the lock may ask for ------------------------------------------------------------------------------------
    function test_default_data_source_is_the_local_controller() {
        var l = createTemporaryObject(lockComp, tc, {auth: createTemporaryObject(authComp, tc), autoFetch: false, tickClock: false})
        compare(l.dataBase, "http://127.0.0.1:6969")
    }
    function test_only_the_listed_routes_are_requested() {
        var l = make({}, true)
        l.currentView = "stats"; l.refreshStats()
        wait(800)
        var allowed = ["/auth/lock-widgets", "/auth/lock-weather", "/auth/lock-stats", "/auth/lock-notifications", "/auth/lock-torch"]
        var got = log()
        verify(got.length >= 5, "the lock did fetch")
        for (var i = 0; i < got.length; i++) {
            if (got[i].path.indexOf("/__") === 0) continue
            verify(allowed.indexOf(got[i].path) >= 0 || /^\/(static\/taos-logo\.png|auth\/lock-avatar\/[a-z0-9-]+)$/.test(got[i].path), "unexpected request " + got[i].path)
        }
    }
    function test_a_path_outside_the_list_is_refused_before_any_request() {
        var l = make({})
        var failed = false
        l.getJson("/auth/pin-login", function () {}, function () { failed = true })
        verify(failed)
        compare(log().filter(function (e) { return e.path === "/auth/pin-login" }).length, 0)
    }

    // ---- clock, date, tabs, panels --------------------------------------------------------------------------------------
    function test_clock_and_date_render() {
        var l = make({locale: Qt.locale("en_US"), now: new Date(2026, 11, 6, 18, 36, 0)})
        compare(one(l, "clock").text.replace(/[\u202f\u00a0]/g, " "), "6:36 PM")
        compare(one(l, "date").text, "Sunday, December 6")
    }
    function test_seven_tabs_in_the_web_order_and_agents_is_the_default() {
        var l = make({})
        var order = ["agents", "projects", "alerts", "mailbox", "phone", "stats", "apps"]
        var xs = []
        for (var i = 0; i < order.length; i++) xs.push(one(l, "tab-" + order[i]).mapToItem(l, 0, 0).x)
        for (i = 1; i < xs.length; i++) verify(xs[i] > xs[i - 1])
        compare(l.currentView, "agents")
    }
    function test_alerts_and_system_panels_render_and_other_tabs_are_empty() {
        var l = make({})
        mouseClick(one(l, "tab-alerts"))
        compare(l.currentView, "alerts")
        tryVerify(function () { return byName(l, "alert-row").length === 0 }, 100)
        l.refreshAlerts()
        tryVerify(function () { return byName(l, "alert-row").length === 2 }, 2000)
        mouseClick(one(l, "tab-stats"))
        tryCompare(one(l, "stats-card"), "visible", true, 2000)
        mouseClick(one(l, "tab-mailbox"))
        compare(one(l, "empty-state").visible, true)
        compare(cards(l), 0)
    }
    function test_system_panel_is_hidden_when_stats_fail() {
        mode("stats", "500")
        var l = make({})
        mouseClick(one(l, "tab-stats")); wait(500)
        compare(one(l, "stats-card").visible, false)
    }
    function test_battery_is_hidden_until_something_supplies_it() {
        var l = make({})
        compare(one(l, "battery").visible, false)
    }

    // ---- no on-screen keyboard: the window's focus object must never accept input method -------------
    // A plain Item has no inputMethodHints (TextInput, TextEdit and TextField do) and is a bare QQuickItem.
    function acceptsInputMethod(it) {
        return it.inputMethodHints !== undefined || String(it).indexOf("QQuickItem(") !== 0
    }
    function focusOk(l) {
        var f = l.Window.activeFocusItem
        verify(f !== null, "the window has an active focus item")
        compare(f.objectName, "focus-sink")
        compare(acceptsInputMethod(f), false)
        compare(Qt.inputMethod.visible, false)
    }
    Component { id: textComp; TextInput { objectName: "rogue-text" } }
    function test_focus_after_load_is_the_sink_and_accepts_no_input_method() {
        var l = make({})
        tryVerify(function () { return l.Window.activeFocusItem !== null }, 1000)
        focusOk(l)
    }
    function test_focus_and_keyboard_hold_through_open_digits_cancel_and_failure() {
        var l = make({})
        l.openKeypad(); focusOk(l)
        press(l, "48"); focusOk(l)
        mouseClick(one(l, "key-cancel")); focusOk(l)
        l.openKeypad(); press(l, "12"); mouseClick(one(l, "key-submit"))
        l.auth.failed(0); focusOk(l)
        l.openKeypad(); focusOk(l)
    }
    function test_focus_is_taken_back_when_something_else_holds_it() {
        var l = make({})
        var t = createTemporaryObject(textComp, l, {})
        t.forceActiveFocus()
        compare(l.Window.activeFocusItem, t)
        l.openKeypad()
        compare(l.Window.activeFocusItem.objectName, "focus-sink")
    }
    function test_control_the_acceptance_check_fails_for_a_text_input() {
        var l = make({})
        var t = createTemporaryObject(textComp, l, {})
        t.forceActiveFocus()
        compare(l.Window.activeFocusItem, t)
        compare(acceptsInputMethod(l.Window.activeFocusItem), true)
        verify(l.Window.activeFocusItem.objectName !== "focus-sink")
    }
}
