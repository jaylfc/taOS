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
    panelWidth: width > 0 && width < 480 ? width - 16 : 276
    title: qsTr("taOS menu")
    dismissible: subview === "" && SystemMenu.armedAction === ""

    property string subview: "" // "" | "recent" | "forcequit"

    Component.onCompleted: {
        SystemMenu.cancelConfirm()
        SystemMenu.refresh()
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
            objectName: "sysRow_about"
            visible: SystemMenu.hasAbout
            title: qsTr("About this computer")
            onActivated: { SystemMenu.openAbout(); root.beginClose() }
        }
        MenuRow {
            objectName: "sysRow_settings"
            visible: SystemMenu.hasSettings
            title: qsTr("Settings")
            onActivated: { SystemMenu.openSettings(); root.beginClose() }
        }
        MenuRow {
            objectName: "sysRow_updates"
            visible: SystemMenu.hasUpdates
            title: qsTr("Updates")
            onActivated: { SystemMenu.openUpdates(); root.beginClose() }
            trailing: Rectangle {
                objectName: "updatesBadge"
                visible: SystemMenu.updateBadge !== ""
                width: Math.max(18, badgeText.implicitWidth + 10)
                height: 18
                radius: 9
                color: Theme.accent
                Text {
                    id: badgeText
                    anchors.centerIn: parent
                    text: SystemMenu.updateBadge
                    color: Theme.ground
                    font.family: Theme.fontStack
                    font.pixelSize: 11
                    font.weight: Font.Bold
                    renderType: Text.NativeRendering
                }
            }
        }
        MenuRow {
            objectName: "sysRow_store"
            visible: SystemMenu.hasStore
            title: qsTr("Store")
            onActivated: { SystemMenu.openStore(); root.beginClose() }
        }

        Divider {
            visible: (SystemMenu.hasAbout || SystemMenu.hasSettings || SystemMenu.hasUpdates || SystemMenu.hasStore)
                     && (SystemMenu.hasRecent || SystemMenu.hasForceQuit)
        }

        MenuRow {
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
            objectName: "sysRow_forcequit"
            visible: SystemMenu.hasForceQuit
            title: qsTr("Force quit")
            onActivated: {
                SystemMenu.refreshWindows()
                root.subview = "forcequit"
            }
            trailing: Text {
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
            objectName: "sysRow_sleep"
            visible: SystemMenu.canSleep
            title: qsTr("Sleep")
            onActivated: { SystemMenu.sleep(); root.beginClose() }
        }
        MenuRow {
            objectName: "sysRow_restart"
            visible: SystemMenu.canRestart
            title: qsTr("Restart")
            emphasized: SystemMenu.armedAction === "restart"
            onActivated: SystemMenu.requestConfirm("restart")
        }
        MenuRow {
            objectName: "sysRow_shutdown"
            visible: SystemMenu.canShutdown
            title: qsTr("Shut down")
            emphasized: SystemMenu.armedAction === "shutdown"
            onActivated: SystemMenu.requestConfirm("shutdown")
        }

        Divider {
            visible: (SystemMenu.canLock || SystemMenu.canSignOut)
                     && (SystemMenu.canSleep || SystemMenu.canRestart || SystemMenu.canShutdown)
        }

        MenuRow {
            objectName: "sysRow_lock"
            visible: SystemMenu.canLock
            title: qsTr("Lock screen")
            onActivated: { SystemMenu.lockScreen(); root.beginClose() }
        }
        MenuRow {
            objectName: "sysRow_signout"
            visible: SystemMenu.canSignOut
            title: qsTr("Sign out")
            emphasized: SystemMenu.armedAction === "signout"
            onActivated: SystemMenu.requestConfirm("signout")
        }

        // Inline two-step confirmation for Restart / Shut down / Sign out
        Rectangle {
            objectName: "confirmCard"
            visible: SystemMenu.armedAction !== ""
            width: parent.width
            height: confirmCol.implicitHeight + 16
            radius: 10
            color: Theme.hover
            border.width: 1
            border.color: Theme.stroke

            Column {
                id: confirmCol
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 }
                spacing: 8
                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: SystemMenu.armedAction === "restart" ? qsTr("Restart this computer now?")
                        : SystemMenu.armedAction === "shutdown" ? qsTr("Shut down this computer now?")
                        : qsTr("Sign out of this session now?")
                    color: Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: 12
                    font.weight: Font.Medium
                    renderType: Text.NativeRendering
                }
                Row {
                    spacing: 8
                    PillButton {
                        objectName: "confirmYes"
                        text: SystemMenu.armedAction === "restart" ? qsTr("Restart")
                            : SystemMenu.armedAction === "shutdown" ? qsTr("Shut down")
                            : qsTr("Sign out")
                        onActivated: {
                            const act = SystemMenu.armedAction
                            SystemMenu.confirmAction(act)
                            root.beginClose()
                        }
                    }
                    PillButton {
                        objectName: "confirmNo"
                        text: qsTr("Cancel")
                        onActivated: SystemMenu.cancelConfirm()
                    }
                }
            }
        }

        ErrorNote {
            width: parent.width
            text: SystemMenu.errorText
        }
    }

    // Subview: Recent items with Clear
    Column {
        objectName: "recentSubview"
        width: parent.width
        visible: root.subview === "recent"
        spacing: 2

        MenuRow {
            objectName: "recentBack"
            title: qsTr("‹ Recent items")
            emphasized: true
            onActivated: root.subview = ""
        }
        Divider {}
        Repeater {
            model: SystemMenu.recentItems
            delegate: MenuRow {
                required property var modelData
                title: modelData.title || ""
                subtitle: modelData.subtitle || ""
                onActivated: {
                    SystemMenu.openRecent(modelData.target || "")
                    root.beginClose()
                }
            }
        }
        Divider { visible: SystemMenu.recentItems.length > 0 }
        MenuRow {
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
    Column {
        objectName: "forceQuitSubview"
        width: parent.width
        visible: root.subview === "forcequit"
        spacing: 2

        MenuRow {
            objectName: "forceQuitBack"
            title: qsTr("‹ Force quit")
            emphasized: true
            onActivated: root.subview = ""
        }
        Divider {}
        Text {
            visible: SystemMenu.runningWindows.length === 0
            width: parent.width - 20
            x: 10
            text: qsTr("No open windows reported.")
            color: Theme.textSecondary
            font.family: Theme.fontStack
            font.pixelSize: 12
            renderType: Text.NativeRendering
        }
        Repeater {
            model: SystemMenu.runningWindows
            delegate: MenuRow {
                required property var modelData
                title: modelData.title || ""
                subtitle: modelData.appId || ""
                actionText: qsTr("Quit")
                actionAlways: true
                onActivated: SystemMenu.forceQuitWindow(modelData.id || 0, modelData.pid || 0)
                onActionTriggered: SystemMenu.forceQuitWindow(modelData.id || 0, modelData.pid || 0)
            }
        }
    }
}
