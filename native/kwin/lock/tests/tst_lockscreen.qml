// SPDX-License-Identifier: AGPL-3.0-or-later
// Unit test for the taOS KWin lock screen (LockScreen.qml), run with qmltestrunner.
//
// It loads the real LockScreen.qml with a mock `authenticator` context object (the PAM
// object the kscreenlocker greeter provides) and pins the Plasma 6 unlock order:
//   - no startAuthenticating() before Enter (the old order started PAM at load, which
//     left a stale PAM conversation after a long lock, so Enter did nothing);
//   - Enter calls startAuthenticating() once and holds the typed password;
//   - respond(<typed password>) happens only after PAM asks for the secret;
//   - a failure resets the field and allows a retry;
//   - the watchdog gives the field back if PAM never answers.
// The mock's *Changed signals are real QML property-change signals, so the product's
// Connections handlers fire exactly as they do against the greeter's authenticator.
import QtQuick
import QtTest
import QtQuick.Controls

TestCase {
    id: tc
    name: "LockScreen"
    when: windowShown

    // The greeter injects `authenticator` as a context property; the loaded LockScreen
    // resolves the bare identifier through this context object.
    property var authenticator: null

    // The mock records calls and exposes the signals LockScreen.qml connects to.
    // promptForSecret/prompt/infoMessage/errorMessage are properties, so assigning them
    // raises the *Changed signals the product listens for. failed/succeeded are explicit.
    function makeMock() {
        return Qt.createQmlObject(
            'import QtQuick; QtObject { '
            + 'property string promptForSecret: ""; '
            + 'property string prompt: ""; '
            + 'property string infoMessage: ""; '
            + 'property string errorMessage: ""; '
            + 'signal failed(int kind); '
            + 'signal succeeded(); '
            + 'property int starts: 0; '
            + 'property int responds: 0; '
            + 'property string lastRespond: ""; '
            + 'function startAuthenticating() { starts++; } '
            + 'function respond(s) { responds++; lastRespond = s; } }',
            tc)
    }

    // Load the real lock screen with the mock and return { lock, mock }.
    function createLock() {
        var mock = makeMock()
        tc.authenticator = mock
        var comp = Qt.createComponent(Qt.resolvedUrl("../org.kde.plasma.desktop/contents/lockscreen/LockScreen.qml"))
        verify(comp.status === Component.Ready, "LockScreen.qml loads: " + comp.errorString())
        var obj = comp.createObject(tc)
        verify(obj !== null, "LockScreen.qml instantiates")
        return { lock: obj, mock: mock }
    }

    // Find the password TextField by its echo mode (the product gives it id: password).
    function findField(obj) {
        var stack = [obj]
        var seen = 0
        while (stack.length && seen < 1000) {
            var it = stack.pop()
            seen++
            if (it.echoMode !== undefined && it.echoMode === TextInput.Password) return it
            var ch = it.children || []
            for (var i = 0; i < ch.length; i++) stack.push(ch[i])
        }
        return null
    }

    // The lock screen shortens its watchdog so the test does not wait 20 s. The product
    // exposes the interval as a property; a build without it (the pre-fix order) keeps its
    // default, which is what the watchdog test then proves is missing.
    function shortenWatchdog(lock) {
        if (lock.watchdogInterval !== undefined) lock.watchdogInterval = 300
    }

    function test_noStartAuthenticatingBeforeEnter() {
        var f = createLock()
        var field = findField(f.lock)
        verify(field !== null, "password field exists")
        // The load-time order defect: startAuthenticating() fired from Component.onCompleted.
        compare(f.mock.starts, 0, "PAM is not started before the user presses Enter")
        compare(f.mock.responds, 0, "no secret is sent before PAM asks")
        f.lock.destroy()
    }

    function test_enterStartsPamOnce() {
        var f = createLock()
        var field = findField(f.lock)
        shortenWatchdog(f.lock)
        // Before Enter: nothing started (the load-time order defect fails here too).
        compare(f.mock.starts, 0, "PAM not started before Enter")
        field.text = "hunter2"
        field.accepted()
        compare(f.mock.starts, 1, "Enter calls startAuthenticating() exactly once")
        compare(f.lock.busy, true, "the field is busy while PAM works")
        // A second Enter while busy must not start PAM again.
        field.accepted()
        compare(f.mock.starts, 1, "Enter while busy does not restart PAM")
        f.lock.destroy()
    }

    function test_respondOnlyAfterPromptForSecret() {
        var f = createLock()
        var field = findField(f.lock)
        shortenWatchdog(f.lock)
        field.text = "hunter2"
        field.accepted()
        // PAM has started but not yet asked for the secret: nothing must be sent.
        compare(f.mock.responds, 0, "no respond before PAM prompts for the secret")
        // PAM asks for the secret (promptForSecretChanged).
        f.mock.promptForSecret = "password: "
        compare(f.mock.responds, 1, "respond fires once PAM asks for the secret")
        compare(f.mock.lastRespond, "hunter2", "the typed password is what gets sent")
        f.lock.destroy()
    }

    function test_respondAlsoOnPromptChanged() {
        var f = createLock()
        var field = findField(f.lock)
        shortenWatchdog(f.lock)
        field.text = "s3cret"
        field.accepted()
        // Some PAM stacks surface the request through promptChanged instead.
        f.mock.prompt = "Password: "
        compare(f.mock.responds, 1, "respond fires on promptChanged too")
        compare(f.mock.lastRespond, "s3cret")
        f.lock.destroy()
    }

    function test_failedResetsAndAllowsRetry() {
        var f = createLock()
        var field = findField(f.lock)
        shortenWatchdog(f.lock)
        field.text = "wrongpass"
        field.accepted()
        f.mock.promptForSecret = "password: "
        compare(f.mock.responds, 1)
        // PAM rejects the password.
        f.mock.failed(0)
        compare(f.lock.busy, false, "a failure clears the busy state")
        compare(field.text, "", "a failure clears the field")
        compare(f.lock.message, "Wrong password. Try again.", "a failure shows the retry message")
        // The user can type and submit again.
        field.text = "rightpass"
        field.accepted()
        compare(f.mock.starts, 2, "a retry starts PAM again")
        f.lock.destroy()
    }

    function test_watchdogGivesFieldBack() {
        var f = createLock()
        var field = findField(f.lock)
        shortenWatchdog(f.lock)
        field.text = "never-answered"
        field.accepted()
        compare(f.mock.responds, 0, "PAM never answered")
        // Wait past the (shortened) watchdog interval.
        wait(500)
        compare(f.lock.busy, false, "the watchdog clears the busy state")
        compare(field.text, "", "the watchdog clears the field")
        compare(f.lock.message, "Unlock did not respond. Try again.", "the watchdog explains the reset")
        f.lock.destroy()
    }

    function relLum(c) {
        function lin(x) { return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4) }
        return 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b)
    }

    function test_scrimKeepsContrastOverPureWhiteWallpaper() {
        var f = createLock()
        var wp = null, scrim = null
        var kids = f.lock.children
        var wpIdx = -1, scrimIdx = -1
        for (var i = 0; i < kids.length; i++) {
            if (kids[i].objectName === "lock-wallpaper") { wp = kids[i]; wpIdx = i }
            if (kids[i].objectName === "lock-wallpaper-scrim") { scrim = kids[i]; scrimIdx = i }
        }
        verify(wp !== null, "lock-wallpaper exists")
        verify(scrim !== null, "lock-wallpaper-scrim exists")
        verify(scrimIdx > wpIdx, "scrim is drawn above lock-wallpaper")

        // Built-in wallpaper (no current-wallpaper-own): uses 25% #0B0B0C layer.
        f.lock.hasOwnWallpaper = false
        compare(scrim.color, Qt.color("#400B0B0C"), "built-in uses 25% scrim")

        // Theme's own picture (current-wallpaper-own present): switches to strong layer (#A60B0B0C).
        f.lock.hasOwnWallpaper = true
        compare(scrim.color, Qt.color("#A60B0B0C"), "theme-own uses strong scrim")
        // Worst case: pure white (#FFFFFF) theme-own wallpaper at wp.opacity over #0B0B0C, then strong scrim.
        var base = 11.0 / 255.0
        var afterWp = base * (1.0 - wp.opacity) + 1.0 * wp.opacity
        var a = scrim.color.a
        var bg = afterWp * (1.0 - a) + scrim.color.r * a
        var bgLum = relLum(Qt.rgba(bg, bg, bg, 1.0))
        var inkContrast = (relLum(f.lock.ink) + 0.05) / (bgLum + 0.05)
        verify(inkContrast >= 4.5, "ink contrast >= 4.5 over pure white (got " + inkContrast + ")")

        // Switching back to built-in restores the 25% scrim.
        f.lock.hasOwnWallpaper = false
        compare(scrim.color, Qt.color("#400B0B0C"), "switching back restores 25% scrim")
        f.lock.destroy()
    }

    // A one pixel picture, and a second one so the two can be told apart.
    readonly property url dot: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    readonly property url notAPicture: Qt.resolvedUrl("tst_lockscreen.qml")

    function test_ownLockPictureElseTheDesktops() {
        var f = createLock()
        var l = f.lock
        l.wallpaperStateDir = Qt.resolvedUrl("no-such-folder")
        wait(300)   // the folder watch has looked; only the values set below count from here on
        var wp = null, scrim = null
        for (var i = 0; i < l.children.length; i++) {
            if (l.children[i].objectName === "lock-wallpaper") wp = l.children[i]
            if (l.children[i].objectName === "lock-wallpaper-scrim") scrim = l.children[i]
        }
        l.wallpaperLink = dot
        l.ownWallpaperLink = dot + "#theme"
        l.lockWallpaperLink = dot + "#lock"
        l.hasWallpaperLink = true
        l.hasOwnWallpaper = true
        l.hasLockWallpaper = true
        compare(wp.source, l.lockWallpaperLink, "the person's own lock picture comes first")
        compare(scrim.color, Qt.color("#400B0B0C"), "it is a shipped picture: the light scrim")
        l.hasLockWallpaper = false
        compare(wp.source, l.ownWallpaperLink, "none: the desktop's")
        l.hasOwnWallpaper = false
        l.lockWallpaperLink = notAPicture
        l.hasLockWallpaper = true
        tryCompare(wp, "source", l.wallpaperLink, 3000, "unreadable: the desktop's")
        l.destroy()
    }

    // The taOS name of a picture and its reflection end at 72% of the height: the password field starts below it.
    function test_passwordFieldLeavesThePicturesNameFree() {
        var f = createLock()
        var l = f.lock
        var sizes = [[1920, 1080], [3840, 1200], [1366, 768]]
        for (var i = 0; i < sizes.length; i++) {
            l.width = sizes[i][0]; l.height = sizes[i][1]
            var box = null
            for (var k = 0; k < l.children.length; k++)
                if (l.children[k].objectName === "lock-password-group") box = l.children[k]
            verify(box !== null, "the password group is there")
            verify(box.y >= l.height * 0.74, "below the name at " + sizes[i] + " (y " + box.y + ")")
            verify(box.y + box.height <= l.height - 40, "still on the screen at " + sizes[i])
        }
        l.destroy()
    }
}
