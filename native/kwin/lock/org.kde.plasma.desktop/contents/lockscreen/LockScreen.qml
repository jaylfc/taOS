// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS lock screen for KWin's screen locker (kscreenlocker_greet). Plain QtQuick only: no Plasma modules.
// The greeter provides `authenticator` (PAM). Colours follow the taOS graphite dark tokens (QML hex is #AARRGGBB).
import QtCore
import Qt.labs.folderlistmodel
import QtQuick
import QtQuick.Controls

Item {
    id: root
    readonly property color ink: "#EDEDEE"
    readonly property color inkDim: "#A3A3A8"
    readonly property color field: "#CC1A1A1C"
    readonly property color hairline: "#24FFFFFF"
    readonly property color danger: "#E0786F"
    property string message: ""
    property bool busy: false
    property string pending: ""

    readonly property url defaultWallpaper: "file:///usr/share/taos/wallpapers/neural/dark-3840x1200.jpg"
    property url wallpaperStateDir: StandardPaths.writableLocation(StandardPaths.HomeLocation) + "/.local/state/taos"
    property url ownWallpaperLink: wallpaperStateDir + "/current-wallpaper-own"
    property url wallpaperLink: wallpaperStateDir + "/current-wallpaper"
    // Only while the person chose a lock screen picture of their own; missing or unreadable, the desktop's shows.
    property url lockWallpaperLink: wallpaperStateDir + "/current-wallpaper-lock"
    property bool hasLockWallpaper: false
    property bool lockLoadFailed: false
    readonly property bool usingLockWallpaper: hasLockWallpaper && !lockLoadFailed
    property bool hasOwnWallpaper: false
    property bool hasWallpaperLink: false
    property bool ownLoadFailed: false
    property bool linkLoadFailed: false
    readonly property bool usingOwnWallpaper: !usingLockWallpaper && hasOwnWallpaper && !ownLoadFailed

    FolderListModel {
        id: wpStateModel
        folder: root.wallpaperStateDir
        showDirs: false
        showDotAndDotDot: false
        showHidden: false
        nameFilters: ["current-wallpaper", "current-wallpaper-own", "current-wallpaper-lock"]
        function syncLinks() {
            var own = false, cur = false, lock = false
            for (var i = 0; i < count; i++) {
                var n = get(i, "fileName")
                if (n === "current-wallpaper-own") own = true
                else if (n === "current-wallpaper") cur = true
                else if (n === "current-wallpaper-lock") lock = true
            }
            if (own !== root.hasOwnWallpaper) root.ownLoadFailed = false
            if (cur !== root.hasWallpaperLink) root.linkLoadFailed = false
            root.hasOwnWallpaper = own
            root.hasWallpaperLink = cur
            if (lock !== root.hasLockWallpaper) root.lockLoadFailed = false
            root.hasLockWallpaper = lock
        }
        onCountChanged: syncLinks()
        onStatusChanged: if (status === FolderListModel.Ready) syncLinks()
    }

    Rectangle { anchors.fill: parent; color: "#0B0B0C" }
    Image {
        id: wallpaperImage
        objectName: "lock-wallpaper"
        anchors.fill: parent
        source: root.usingLockWallpaper ? root.lockWallpaperLink
              : (root.hasOwnWallpaper && !root.ownLoadFailed) ? root.ownWallpaperLink
              : (root.hasWallpaperLink && !root.linkLoadFailed) ? root.wallpaperLink
              : root.defaultWallpaper
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        cache: false
        opacity: 0.55
        onStatusChanged: {
            if (status === Image.Error) {
                if (source === root.lockWallpaperLink) root.lockLoadFailed = true
                else if (source === root.ownWallpaperLink) root.ownLoadFailed = true
                else if (source === root.wallpaperLink) root.linkLoadFailed = true
            }
        }
    }
    // 25% #0B0B0C over built-in dark wallpapers; strong layer over a theme's own picture (may be bright).
    Rectangle {
        objectName: "lock-wallpaper-scrim"
        anchors.fill: parent
        color: root.usingOwnWallpaper ? "#A60B0B0C" : "#400B0B0C"
    }

    Column {
        id: clock
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.16
        spacing: 4
        Text {
            id: time
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.ink
            font.family: "Inter"; font.pixelSize: 96; font.weight: Font.Light
            text: Qt.formatTime(new Date(), "HH:mm")
        }
        Text {
            id: date
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.ink
            font.family: "Inter"; font.pixelSize: 20
            text: Qt.formatDate(new Date(), "dddd d MMMM")
        }
        Timer {
            interval: 1000; running: true; repeat: true
            onTriggered: { time.text = Qt.formatTime(new Date(), "HH:mm"); date.text = Qt.formatDate(new Date(), "dddd d MMMM"); }
        }
    }

    Column {
        objectName: "lock-password-group"
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.78   // below the taOS name in the picture (its reflection ends between 72 and 73% in every size)
        spacing: 12
        width: 280

        TextField {
            id: password
            width: parent.width; height: 40
            echoMode: TextInput.Password
            placeholderText: "Password"
            placeholderTextColor: root.inkDim
            color: root.ink
            font.family: "Inter"; font.pixelSize: 14
            horizontalAlignment: TextInput.AlignHCenter
            enabled: !root.busy
            focus: true
            background: Rectangle { radius: 20; color: root.field; border.width: 1; border.color: password.activeFocus ? "#4DFFFFFF" : root.hairline }
            Keys.onEscapePressed: text = ""
            onAccepted: {
                if (text.length === 0 || root.busy) return;
                // Plasma 6 flow: start PAM now; send the secret when PAM asks for it.
                root.pending = text; root.busy = true; root.message = "";
                watchdog.restart();
                authenticator.startAuthenticating();
            }
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            color: root.message.length ? root.danger : root.ink
            font.family: "Inter"; font.pixelSize: 13
            text: root.message.length ? root.message : "Enter your password to unlock"
            wrapMode: Text.WordWrap
        }
    }

    Connections {
        target: authenticator
        function onPromptForSecretChanged() {
            if (root.pending.length) { authenticator.respond(root.pending); root.pending = ""; }
        }
        function onPromptChanged() {
            if (root.pending.length) { authenticator.respond(root.pending); root.pending = ""; }
        }
        function onFailed(kind) {
            watchdog.stop(); root.pending = "";
            root.busy = false; password.text = ""; password.forceActiveFocus();
            root.message = "Wrong password. Try again.";
        }
        function onSucceeded() { watchdog.stop(); root.pending = ""; Qt.quit(); }
        function onInfoMessageChanged() { if (authenticator.infoMessage) root.message = authenticator.infoMessage; }
        function onErrorMessageChanged() { if (authenticator.errorMessage) root.message = authenticator.errorMessage; }
    }
    // Never hang silently: if PAM does not answer, give the field back.
    // The interval is a property so the unit test can shorten it.
    property int watchdogInterval: 20000
    Timer {
        id: watchdog
        interval: root.watchdogInterval
        onTriggered: {
            root.pending = ""; root.busy = false; password.text = ""; password.forceActiveFocus();
            root.message = "Unlock did not respond. Try again.";
        }
    }
    Component.onCompleted: password.forceActiveFocus()
}
