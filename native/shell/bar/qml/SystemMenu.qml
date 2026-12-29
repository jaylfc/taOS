// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The taOS top-left system menu (tsk-lgwuhe).
// Uses the same glass MenuFrame, radius and typography as the network/audio/display menus.
// No dead rows: any row whose service or binary is absent is hidden.
// Restart, Shut down and Sign out ask for confirmation before running.
MenuFrame {
    id: root
    objectName: "systemMenu"
    anchorLeft: true
    padding: 8  // a menu, tighter and less round than the panels
    rowSpacing: 2
    panelRadius: Math.round(14 * Theme.radiusScale)
    panelWidth: width > 0 && width < 480 ? width - 16 : 276
    title: qsTr("taOS menu")
    dismissible: subview === "" && SystemMenu.armedAction === ""

    property string subview: "" // "" | "recent" | "forcequit"

    Component.onCompleted: {
        SystemMenu.cancelConfirm()
        SystemMenu.refresh()
    }
    Component.onDestruction: SystemMenu.cancelConfirm()

    // The menu closes only when what was asked for worked; otherwise it stays and says what did not.
    Connections {
        target: SystemMenu
        function onDone() {
            root.subview = ""
            SystemMenu.cancelConfirm()
            root.beginClose()
        }
    }

    // Keyboard: the question opens on Cancel, and Cancel goes back to the row that asked.
    readonly property string armed: SystemMenu.armedAction
    property string lastArmed: ""
    onArmedChanged: {
        if (armed !== "") {
            lastArmed = armed
            Qt.callLater(confirmCard.focusCancel)
        } else if (lastArmed !== "") {
            const row = lastArmed === "restart" ? restartRow : lastArmed === "shutdown" ? shutdownRow : signoutRow
            lastArmed = ""
            if (!closing) row.forceActiveFocus()
        }
    }

    onDismissAttempt: {
        if (SystemMenu.armedAction !== "") {
            SystemMenu.cancelConfirm()
        } else if (subview !== "") {
            subview = ""
        } else {
            beginClose()
        }
    }

    component Divider: Rectangle {
        width: parent ? parent.width - 16 : 240
        x: 8
        height: 1
        color: Theme.hairline
    }

    // Main menu rows
    Column {
        id: mainList
        width: parent.width
        visible: root.subview === ""
        spacing: 2

        MenuRow {
            plain: true
            objectName: "sysRow_about"
            visible: SystemMenu.hasAbout
            title: qsTr("About this computer")
            onActivated: SystemMenu.openAbout()
        }
        MenuRow {
            plain: true
            objectName: "sysRow_settings"
            visible: SystemMenu.hasSettings
            title: qsTr("Settings")
            onActivated: SystemMenu.openSettings()
        }
        MenuRow {
            plain: true
            objectName: "sysRow_updates"
            visible: SystemMenu.hasUpdates
            title: qsTr("Updates")
            accessibleName: SystemMenu.updateAvailable ? qsTr("Updates, an update is available") : qsTr("Updates")
            onActivated: SystemMenu.openUpdates()
            trailing: Rectangle {
                objectName: "updatesBadge"
                visible: SystemMenu.updateAvailable
                width: 8
                height: 8
                radius: 4
                color: Theme.accent
            }
        }
        MenuRow {
            plain: true
            objectName: "sysRow_store"
            visible: SystemMenu.hasStore
            title: qsTr("Store")
            onActivated: SystemMenu.openStore()
        }

        Divider {
            visible: (SystemMenu.hasAbout || SystemMenu.hasSettings || SystemMenu.hasUpdates || SystemMenu.hasStore)
                     && (SystemMenu.hasRecent || SystemMenu.hasForceQuit)
        }

        MenuRow {
            plain: true
            objectName: "sysRow_recent"
            visible: SystemMenu.hasRecent
            title: qsTr("Recent items")
            onActivated: root.subview = "recent"
            trailing: Text {
                text: "›"
                color: Theme.textSecondary
                font.family: Theme.fontStack
                font.pixelSize: 14
                renderType: Text.NativeRendering
            }
        }
        MenuRow {
            plain: true
            objectName: "sysRow_forcequit"
            visible: SystemMenu.hasForceQuit
            title: qsTr("Force quit")
            onActivated: {
                if (!SystemMenu.hasWindowTool) {
                    SystemMenu.openActivity()
                    return
                }
                SystemMenu.refreshWindows()
                root.subview = "forcequit"
            }
            trailing: Text {
                visible: SystemMenu.hasWindowTool
                text: "›"
                color: Theme.textSecondary
                font.family: Theme.fontStack
                font.pixelSize: 14
                renderType: Text.NativeRendering
            }
        }

        Divider {
            visible: (SystemMenu.canSleep || SystemMenu.canRestart || SystemMenu.canShutdown)
                     && (SystemMenu.hasAbout || SystemMenu.hasSettings || SystemMenu.hasStore || SystemMenu.hasRecent || SystemMenu.hasForceQuit)
        }

        MenuRow {
            plain: true
            objectName: "sysRow_sleep"
            visible: SystemMenu.canSleep
            title: qsTr("Sleep")
            onActivated: SystemMenu.sleep()
        }
        MenuRow {
            plain: true
            id: restartRow
            objectName: "sysRow_restart"
            visible: SystemMenu.canRestart
            title: qsTr("Restart")
            emphasized: SystemMenu.armedAction === "restart"
            onActivated: {
                SystemMenu.requestConfirm("restart")
                Qt.callLater(confirmCard.focusCancel)
            }
        }
        MenuRow {
            plain: true
            id: shutdownRow
            objectName: "sysRow_shutdown"
            visible: SystemMenu.canShutdown
            title: qsTr("Shut down")
            emphasized: SystemMenu.armedAction === "shutdown"
            onActivated: {
                SystemMenu.requestConfirm("shutdown")
                Qt.callLater(confirmCard.focusCancel)
            }
        }

        Divider {
            visible: (SystemMenu.canLock || SystemMenu.canSignOut)
                     && (SystemMenu.canSleep || SystemMenu.canRestart || SystemMenu.canShutdown)
        }

        MenuRow {
            plain: true
            objectName: "sysRow_lock"
            visible: SystemMenu.canLock
            title: qsTr("Lock screen")
            onActivated: SystemMenu.lockScreen()
        }
        MenuRow {
            plain: true
            id: signoutRow
            objectName: "sysRow_signout"
            visible: SystemMenu.canSignOut
            title: qsTr("Sign out")
            emphasized: SystemMenu.armedAction === "signout"
            onActivated: {
                SystemMenu.requestConfirm("signout")
                Qt.callLater(confirmCard.focusCancel)
            }
        }

        // Inline two-step confirmation for Restart / Shut down / Sign out
        SystemConfirmCard {
            id: confirmCard
        }
    }

    // Subview: Recent items with Clear
    Column {
        objectName: "recentSubview"
        width: parent.width
        visible: root.subview === "recent"
        spacing: 2

        MenuRow {
            plain: true
            objectName: "recentBack"
            title: qsTr("‹ Recent items")
            emphasized: true
            onActivated: root.subview = ""
        }
        Divider {}
        Repeater {
            model: SystemMenu.recentItems
            delegate: MenuRow {
                plain: true
                required property var modelData
                title: modelData.title || ""
                subtitle: modelData.subtitle || ""
                onActivated: SystemMenu.openRecent(modelData.target || "")
            }
        }
        Divider { visible: SystemMenu.recentItems.length > 0 }
        MenuRow {
            plain: true
            objectName: "recentClear"
            visible: SystemMenu.recentItems.length > 0
            title: qsTr("Clear recent items")
            onActivated: {
                SystemMenu.clearRecent()
                root.subview = ""
            }
        }
    }

    // Subview: Force quit running windows
    SystemForceQuit {
        objectName: "forceQuitSubview"
        width: parent.width
        visible: root.subview === "forcequit"
        onBack: root.subview = ""
    }

    ErrorNote {
        objectName: "systemError"
        width: parent.width
        text: SystemMenu.errorText
        onDismissed: SystemMenu.clearError()
    }
}
