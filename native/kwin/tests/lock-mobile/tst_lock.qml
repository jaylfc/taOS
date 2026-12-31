// SPDX-License-Identifier: AGPL-3.0-or-later
// QML tests of the taOS phone lock screen against a stub authenticator and a stub controller
// (stub_server.py on 127.0.0.1:17969). Run by run-lock-tests.sh. Refusing and malformed cases come first.
import QtCore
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

    Component { id: memoryComp; Settings { property int pinLength: 0 } }
    Component { id: lockComp; LockScreen { width: 540; height: 1200 } }
    Component {
        id: authComp
        QtObject {
            signal succeeded()
            signal failed(int kind)
            property string infoMessage: ""
            property string errorMessage: ""
            property bool hadPrompt: true
            property var calls: []
            function startAuthenticating() { calls.push(["start"]) }
            function respond(p) { calls.push(["respond", String(p)]) }
            function responds() { var r = []; for (var i = 0; i < calls.length; i++) if (calls[i][0] === "respond") r.push(calls[i][1]); return r }
        }
    }

    Component {
        id: noFlagComp                            // an authenticator without the hadPrompt property at all
        QtObject {
            signal succeeded()
            function startAuthenticating() { }
            function respond(p) { }
        }
    }

    // Behaves as kscreenlocker 6.7.5 (greeter/pamauthenticator.cpp): signals arrive queued; a wrong PIN names a delay and
    // then fails; an attempt started inside that delay fails at once; a PIN sent with no attempt open is lost.
    Component {
        id: pamComp
        QtObject {
            id: pam
            signal succeeded()
            signal failed(int kind)
            signal loginFailedDelayStarted(int kind, var authenticator, int usec)
            property string infoMessage: ""
            property string errorMessage: ""
            property string right: "4826"
            property int delayMs: 600
            property bool namesDelay: true
            property bool open: false
            property real allowedAt: 0
            property int starts: 0
            property int fails: 0
            property int tooSoon: 0
            property bool asks: true          // false: succeeds without ever asking, as a blank password does
            property bool hadPrompt: false
            property int wins: 0
            property var queue: []
            property Timer pump: Timer { interval: 1; repeat: true; running: pam.queue.length > 0; onTriggered: { var f = pam.queue[0]; pam.queue = pam.queue.slice(1); f() } }
            function later(f) { queue = queue.concat([f]) }
            function fail() { fails++; failed(0) }
            function win() { wins++; succeeded() }
            function reject() {
                open = false
                allowedAt = Date.now() + delayMs
                if (namesDelay) loginFailedDelayStarted(0, null, delayMs * 1000)
                fail()
            }
            function startAuthenticating() {
                if (open) return
                starts++
                if (Date.now() < allowedAt) { tooSoon++; later(fail); return }
                if (!asks) { later(win); return }
                open = true
                hadPrompt = true
            }
            function respond(p) { if (open) later(function () { if (String(p) === right) { open = false; win() } else reject() }) }
            function cancel() { if (open) later(reject) }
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
        var p = {dataBase: stub, auth: a, quitOnUnlock: false, tickClock: false, fetchTimeoutMs: 400, autoFetch: fetch === undefined ? false : fetch,
                 pinMemoryFile: newMemory()}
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
    }

    // ---- against an authenticator that delays after a wrong PIN, as the real one does ------------------------------
    function pamLock(authProps, props) {
        var l = make(props || {})
        l.auth = createTemporaryObject(pamComp, tc, authProps || {})
        return l
    }
    // ---- the PIN checked by itself ---------------------------------------------------------------------------
    property int memoryNumber: 0
    function newMemory() { return StandardPaths.writableLocation(StandardPaths.HomeLocation) + "/lock-" + Date.now() + "-" + (++memoryNumber) + "/pin.conf" }
    function strict(right, file) {
        var p = createTemporaryObject(pamComp, tc, {right: right, delayMs: 300})
        var l = make({auth: p, pinMemoryFile: file, retryMarginMs: 50, buttonAfterMs: 400})
        l.openKeypad()
        return {lock: l, pam: p}
    }
    function unlockOnce(right, file) {
        var s = strict(right, file)
        press(s.lock, right)
        mouseClick(one(s.lock, "key-submit"))
        tryCompare(s.lock, "unlocked", true)
        // The greeter ends after an unlock. Left alive, its settings would write the old length again half a second later.
        s.lock.destroy()
        wait(20)
    }
    function test_the_pin_is_checked_by_itself_after_one_unlock() {
        var file = newMemory(), first = strict("2580", file)
        compare(first.lock.buttonShown, true)
        press(first.lock, "2580"); wait(80)
        compare(first.lock.unlocked, false)              // nothing is known yet: only the button sends it
        mouseClick(one(first.lock, "key-submit"))
        tryCompare(first.lock, "unlocked", true)
        var s = strict("2580", file)
        compare(s.lock.buttonShown, false)
        press(s.lock, "258"); wait(50)
        compare(s.lock.unlocked, false)
        press(s.lock, "0")
        tryCompare(s.lock, "unlocked", true)
        compare(s.pam.wins, 1)
    }
    function test_only_the_number_of_digits_is_kept() {
        var file = newMemory()
        unlockOnce("7319", file)
        var x = new XMLHttpRequest()
        x.open("GET", file, false); x.send()
        verify(/^pinLength=4$/m.test(x.responseText), x.responseText)
        verify(x.responseText.indexOf("7319") < 0)
    }
    function test_a_wrong_pin_teaches_nothing_and_is_sent_once() {
        var file = newMemory()
        unlockOnce("2580", file)
        var s = strict("2580", file)
        press(s.lock, "1111")
        tryCompare(s.pam, "fails", 1)
        wait(500)
        compare(s.pam.fails, 1)
        compare(s.pam.tooSoon, 0)
        compare(s.lock.pinMessage, "Wrong PIN. Try again.")
        compare(s.lock.knownLength, 4)
        press(s.lock, "2580")
        tryCompare(s.lock, "unlocked", true)
        var other = newMemory(), n = strict("2580", other)
        press(n.lock, "111"); mouseClick(one(n.lock, "key-submit"))
        tryCompare(n.pam, "fails", 1)
        compare(n.lock.knownLength, 0)
    }
    function test_a_whole_pin_typed_during_the_delay_is_checked_when_it_is_over() {
        var file = newMemory()
        unlockOnce("2580", file)
        var s = strict("2580", file)
        press(s.lock, "1111")
        tryCompare(s.pam, "fails", 1)
        press(s.lock, "2580")
        compare(s.lock.unlocked, false)
        tryCompare(s.lock, "unlocked", true)
        compare(s.pam.tooSoon, 0)
        compare(s.pam.fails, 1)
    }
    function test_a_deleted_digit_can_be_put_right() {
        var file = newMemory()
        unlockOnce("2580", file)
        var s = strict("2580", file)
        press(s.lock, "259")
        mouseClick(one(s.lock, "key-delete"))
        press(s.lock, "80")
        tryCompare(s.lock, "unlocked", true)
        compare(s.pam.fails, 0)
    }
    function test_a_shorter_new_pin_brings_the_button_back() {
        var file = newMemory()
        unlockOnce("258046", file)
        var s = strict("2580", file)
        press(s.lock, "2580")
        compare(s.lock.buttonShown, false)
        mouseClick(one(s.lock, "key-submit"))            // away means away
        wait(50)
        compare(s.lock.unlocked, false)
        tryCompare(s.lock, "buttonShown", true)
        mouseClick(one(s.lock, "key-submit"))
        tryCompare(s.lock, "unlocked", true)
        compare(strict("2580", file).lock.knownLength, 4)
    }
    function test_a_longer_new_pin_is_not_refused_for_ever() {
        var file = newMemory()
        unlockOnce("2580", file)
        var s = strict("258046", file)
        for (var i = 1; i <= 2; i++) {
            press(s.lock, "2580")
            tryCompare(s.pam, "fails", i)
            tryCompare(s.lock, "retryWait", false)
        }
        compare(s.lock.buttonShown, true)
        press(s.lock, "258046"); wait(80)
        compare(s.pam.fails, 2)
        mouseClick(one(s.lock, "key-submit"))
        tryCompare(s.lock, "unlocked", true)
        compare(strict("258046", file).lock.knownLength, 6)
    }
    function test_a_number_nobody_can_have_typed_is_not_believed_data() { return [{tag: "minus", n: -4}, {tag: "too many", n: 400}] }
    function test_a_number_nobody_can_have_typed_is_not_believed(row) {
        var file = newMemory()
        var m = createTemporaryObject(memoryComp, tc, {location: file})
        m.setValue("pinLength", row.n)
        m.sync()
        var s = strict("2580", file)
        compare(s.lock.knownLength, 0)
        compare(s.lock.buttonShown, true)
    }

    function test_after_a_wrong_pin_one_new_attempt_starts_once_the_delay_is_over() {
        var l = pamLock({}, {retryMarginMs: 50})
        l.openKeypad(); press(l, "1111"); mouseClick(one(l, "key-submit"))
        tryCompare(l, "pinMessage", "Wrong PIN. Try again.", 500)
        var before = l.auth.starts
        wait(300)
        compare(l.auth.starts, before, "nothing is started during the delay")
        wait(700)
        compare(l.auth.tooSoon, 0)
        compare(l.auth.fails, 1)
        compare(l.auth.starts, before + 1)
        compare(l.auth.open, true)
    }
    function test_the_right_pin_typed_during_the_delay_is_kept_and_unlocks() {
        var l = pamLock({}, {retryMarginMs: 50})
        l.openKeypad(); press(l, "1111"); mouseClick(one(l, "key-submit"))
        tryCompare(l, "pinMessage", "Wrong PIN. Try again.", 500)
        press(l, "4826")
        mouseClick(one(l, "key-submit"))          // too early: nothing is sent and nothing is lost
        compare(one(l, "keypad").pin, "4826")
        compare(l.authBusy, false)
        tryCompare(l, "retryWait", false, 1500)
        mouseClick(one(l, "key-submit"))
        tryCompare(l, "unlocked", true, 500)
        compare(l.auth.fails, 1)
    }
    function test_closing_and_reopening_during_the_delay_does_not_start_early() {
        var l = pamLock({}, {retryMarginMs: 50})
        l.openKeypad(); press(l, "1111"); mouseClick(one(l, "key-submit"))
        tryCompare(l.auth, "fails", 1, 500)
        mouseClick(one(l, "key-cancel")); l.openKeypad()
        wait(200)
        compare(l.auth.tooSoon, 0)
        tryCompare(l.auth, "open", true, 1500)
        compare(l.auth.fails, 1)
    }
    function test_an_authenticator_that_names_no_delay_gets_the_fallback() {
        var l = pamLock({namesDelay: false}, {retryFallbackMs: 700, retryMarginMs: 50})
        l.openKeypad(); press(l, "1111"); mouseClick(one(l, "key-submit"))
        tryCompare(l.auth, "fails", 1, 500)
        wait(400); compare(l.auth.open, false)
        tryCompare(l.auth, "open", true, 1000)
        compare(l.auth.tooSoon, 0)
    }
    function test_suspend_drops_the_digits_and_does_not_say_wrong_pin() {
        var l = pamLock({}, {retryMarginMs: 50})
        l.openKeypad(); press(l, "48")
        l.auth.cancel()                           // what the greeter does before sleep
        tryCompare(l.auth, "fails", 1, 500)
        compare(one(l, "keypad").pin, "")
        compare(l.pinMessage, "")
        wait(900)
        compare(l.auth.fails, 1)
    }
    function test_a_success_without_a_prompt_does_not_unlock() {
        // pam_unix with nullok accepts a blank password, and pam_permit accepts anything, without asking for a PIN.
        var l = pamLock({asks: false})
        l.openKeypad()
        tryCompare(l.auth, "wins", 1, 500)
        compare(l.unlocked, false)
        compare(l.pinMessage, "No PIN is set.")
        press(l, "12"); mouseClick(one(l, "key-submit"))
        tryCompare(l.auth, "wins", 2, 500)
        compare(l.unlocked, false)
        compare(l.authBusy, false)
        compare(one(l, "keypad").pin, "")
    }
    function test_a_success_that_cannot_say_it_asked_does_not_unlock() {
        var l = make({}); l.auth = createTemporaryObject(noFlagComp, tc)
        l.openKeypad(); press(l, "4826"); mouseClick(one(l, "key-submit"))
        l.auth.succeeded()
        compare(l.unlocked, false)
        compare(l.pinMessage, "No PIN is set.")
    }
    function test_locking_again_drops_the_digits() {
        // KWin writes `locked` on the root item each time it is asked to lock: before sleep, and by
        // taos-screen-guard just before the panel goes off.
        var l = pamLock()
        for (var i = 0; i < 2; i++) {
            l.openKeypad(); press(l, "4826")
            compare(one(l, "keypad").pin, "4826")
            l.locked = true
            compare(l.keypadOpen, false, "round " + i)
            compare(one(l, "keypad").pin, "")
        }
        l.openKeypad(); press(l, "4826"); mouseClick(one(l, "key-submit"))
        tryCompare(l, "unlocked", true, 500)
    }
    function test_no_attempt_is_open_until_the_keypad_is() {
        var l = pamLock()
        compare(l.auth.starts, 0)
        l.openKeypad()
        compare(l.auth.starts, 1)
    }
    function test_typed_digits_are_dropped_after_a_while_without_a_key() {
        var l = pamLock({}, {idleCloseMs: 400})
        l.openKeypad(); press(l, "48")
        wait(250); press(l, "26"); wait(250)
        compare(one(l, "keypad").pin, "4826", "a key press starts the wait again")
        tryCompare(l, "keypadOpen", false, 600)
        compare(one(l, "keypad").pin, "")
        one(l, "keypad").submit()
        wait(50)
        compare(l.unlocked, false)
    }
    function test_an_old_idle_wait_does_not_close_a_reopened_keypad() {
        var l = pamLock({}, {idleCloseMs: 500})
        l.openKeypad(); press(l, "48"); mouseClick(one(l, "key-cancel"))
        wait(300); l.openKeypad(); wait(300)
        compare(l.keypadOpen, true)
        tryCompare(l, "keypadOpen", false, 600)
    }
    function test_the_idle_wait_is_shorter_than_the_screen_off_time() {
        verify(make({}).idleCloseMs < 30000, "taos-screen-guard turns the panel off after 30 s on the lock")
    }
    function test_no_answer_ends_the_wait_with_a_message() {
        var l = make({answerTimeoutMs: 200})
        l.openKeypad(); press(l, "4826"); mouseClick(one(l, "key-submit"))
        compare(l.authBusy, true)
        tryCompare(l, "authBusy", false, 1000)
        compare(l.pinMessage, "Unlock did not respond. Try again.")
        compare(l.unlocked, false)
    }
    function test_pam_text_is_not_read_as_markup() {
        var l = make({}); l.openKeypad()
        l.auth.errorMessage = "<b>x</b>"
        compare(one(l, "pin-message").textFormat, Text.PlainText)
        compare(one(l, "pin-message").text, "<b>x</b>")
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
        compare(l.authBusy, true)                // PAM still has to answer for the PIN already sent
        compare(l.unlocked, false)
        l.auth.failed(0)
        compare(l.authBusy, false)
        compare(l.pinMessage, "")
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
        var l = make({retryFallbackMs: 50, retryMarginMs: 0})
        l.openKeypad(); press(l, "4826")
        mouseClick(one(l, "key-submit"))
        mouseClick(one(l, "key-submit"))
        compare(l.auth.responds().length, 1)
        l.submitPin("4826")                       // and the root guard on its own, past the pad's
        l.submitPin("4826")
        compare(l.auth.responds().length, 1)
        l.auth.failed(0)                          // control: once the attempt and its delay end a new one is accepted
        tryCompare(l, "retryWait", false, 1000)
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
        var l = make({fetchTimeoutMs: 4000})      // one request each, never repeated: a busy machine must not time it out
        mouseClick(one(l, "tab-alerts"))
        compare(l.currentView, "alerts")
        tryVerify(function () { return byName(l, "alert-row").length === 0 }, 100)
        l.refreshAlerts()
        tryVerify(function () { return byName(l, "alert-row").length === 2 }, 8000)
        mouseClick(one(l, "tab-stats"))
        tryCompare(one(l, "stats-card"), "visible", true, 8000)
        mouseClick(one(l, "tab-mailbox"))
        compare(one(l, "empty-state").visible, true)
        compare(cards(l), 0)
    }
    function test_a_tab_opened_from_an_empty_feed_shows_its_content() {
        var l = make({fetchTimeoutMs: 4000})
        wait(100)                                 // the feed is laid out and has nothing in it
        mouseClick(one(l, "tab-mailbox"))
        tryVerify(function () { return one(l, "empty-state").visible && one(l, "feed").height > 0 }, 2000)
        mouseClick(one(l, "tab-agents")); wait(100)
        mouseClick(one(l, "tab-stats"))
        tryVerify(function () { return one(l, "stats-card").visible && one(l, "feed").height > 100 }, 8000)
    }
    function test_an_empty_feed_does_not_take_the_swipe() {
        var l = make({}); wait(100)
        var f = one(l, "feed")
        drag(l, f.x + f.width / 2, f.y, f.x + f.width / 2, f.y - 200)
        compare(l.keypadOpen, true)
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
    function test_scrim_keeps_contrast_over_pure_white_wallpaper() {
        var l = make({})
        var wp = one(l, "lock-wallpaper")
        var scrim = one(l, "lock-wallpaper-scrim")
        var wpIdx = -1, scrimIdx = -1
        for (var i = 0; i < l.children.length; i++) {
            if (l.children[i] === wp) wpIdx = i
            if (l.children[i] === scrim) scrimIdx = i
        }
        verify(scrimIdx > wpIdx, "scrim is drawn above lock-wallpaper")

        // Built-in wallpaper: 25% #0B0B0C layer.
        l.hasOwnWallpaper = false
        compare(scrim.color, Qt.color("#400B0B0C"), "built-in uses 25% scrim")

        // Theme's own picture: strong layer (#AD0B0B0C), >= 4.5 over pure white with solid #EDEDEE ink.
        l.hasOwnWallpaper = true
        compare(scrim.color, Qt.color("#AD0B0B0C"), "theme-own uses strong scrim")
        function lin(x) { return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4) }
        var base = 20.0 / 255.0
        var afterWp = base * 0.45 + 1.0 * 0.55
        var a = scrim.color.a
        var bg = afterWp * (1.0 - a) + scrim.color.r * a
        var bgLum = lin(bg)
        var inkLum = lin(0xED / 255.0)
        verify((inkLum + 0.05) / (bgLum + 0.05) >= 4.5, "lock ink contrast >= 4.5 over pure white")

        // Switching back to built-in restores 25% scrim.
        l.hasOwnWallpaper = false
        compare(scrim.color, Qt.color("#400B0B0C"), "switching back restores 25% scrim")
    }

    function test_own_lock_picture_else_the_desktops() {
        var dot = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
        var l = make({wallpaperStateDir: Qt.resolvedUrl("no-such-folder")})
        wait(300)   // the folder watch has looked; only the values set below count from here on
        var wp = one(l, "lock-wallpaper"), scrim = one(l, "lock-wallpaper-scrim")
        l.wallpaperLink = dot
        l.ownWallpaperLink = dot + "#theme"
        l.lockWallpaperLink = dot + "#lock"
        l.hasWallpaperLink = true
        l.hasOwnWallpaper = true
        l.hasLockWallpaper = true
        compare(String(wp.source), String(l.lockWallpaperLink), "the person's own lock picture comes first")
        compare(scrim.color, Qt.color("#400B0B0C"), "it is a shipped picture: the light scrim")
        l.hasLockWallpaper = false
        compare(String(wp.source), String(l.ownWallpaperLink), "none: the desktop's")
        l.hasOwnWallpaper = false
        l.lockWallpaperLink = Qt.resolvedUrl("tst_lock.qml")   // not a picture
        l.hasLockWallpaper = true
        tryCompare(l, "lockLoadFailed", true, 3000)
        compare(String(wp.source), String(l.wallpaperLink), "unreadable: the desktop's")
    }
}
