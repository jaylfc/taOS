// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// Software update: one card that says where this computer stands, with the one thing to do about it; then going
// back, then what has happened. All of it comes from taos-desktop-update (see UpdatePage).
PageBase {
    id: page
    sectionId: "updates"
    readonly property var up: Settings.updates
    readonly property string view: up.view
    readonly property bool narrow: contentWidth < 420
    property bool confirmBack: false

    readonly property string headline: ({
        checking: qsTr("Looking for a new version"),
        available: qsTr("A new version is ready"),
        uptodate: qsTr("Your desktop is up to date"),
        offline: qsTr("Cannot check right now"),
        unverified: qsTr("Nothing safe to install"),
        error: qsTr("The check did not work"),
        working: qsTr("Updating your desktop"),
        missing: qsTr("Software update is not set up on this computer")
    })[view] || ""
    readonly property string detail: view === "available" ? up.offerText
        : view === "working" ? up.step
        : view === "uptodate" || view === "checking" || view === "missing" ? "" : up.message

    onViewChanged: { confirmBack = false; Settings.announce(page, headline) }
    Component.onCompleted: up.refresh()

    // the result of the last action stays until the next one
    Rectangle {
        objectName: "updateOutcome"
        width: parent.width
        visible: page.up.outcome.length > 0 && page.view !== "working"
        height: outcome.implicitHeight + 24
        radius: 10
        color: TaosStyle.surface
        border.width: 1
        border.color: page.up.outcome === "failed" ? TaosStyle.danger : TaosStyle.ok
        Accessible.role: Accessible.AlertMessage
        Accessible.name: outcome.text
        Txt {
            id: outcome
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 16 }
            text: page.up.outcomeText
            textFormat: Text.PlainText
            color: page.up.outcome === "failed" ? TaosStyle.danger : TaosStyle.text
            Accessible.ignored: true
        }
    }

    Rectangle {
        objectName: "updateCard"
        width: parent.width
        height: card.implicitHeight + 40
        radius: 12
        color: TaosStyle.surface
        border.width: 1
        border.color: TaosStyle.hairline
        Accessible.role: Accessible.Grouping
        Accessible.name: page.headline
        Accessible.description: page.detail

        ColumnLayout {
            id: card
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20 }
            spacing: 14

            GridLayout {
                Layout.fillWidth: true
                columns: page.narrow ? 1 : 2
                columnSpacing: 16
                rowSpacing: 14
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Txt {
                        Layout.fillWidth: true
                        text: page.headline
                        font.pixelSize: TaosStyle.titleSize
                        font.weight: Font.DemiBold
                        Accessible.role: Accessible.Heading
                    }
                    Txt {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: page.detail
                        textFormat: Text.PlainText
                        color: TaosStyle.textSecondary
                    }
                }
                Btn {
                    objectName: "updateButton"
                    visible: page.view === "available"
                    kind: "accent"
                    text: qsTr("Update")
                    Layout.fillWidth: page.narrow
                    implicitHeight: 34
                    onClicked: page.up.install()
                }
                Btn {
                    objectName: "checkButton"
                    visible: page.view === "uptodate" || page.view === "offline" || page.view === "error" || page.view === "unverified"
                    text: page.view === "uptodate" ? qsTr("Check again") : qsTr("Try again")
                    Layout.fillWidth: page.narrow
                    onClicked: page.up.refresh()
                }
            }

            C.ProgressBar {
                id: bar
                objectName: "updateProgress"
                visible: page.view === "working"
                Layout.fillWidth: true
                from: 0; to: 100
                value: page.up.percent
                Accessible.name: qsTr("Update progress")
                Accessible.description: qsTr("%1 percent").arg(page.up.percent)
                background: Rectangle { implicitHeight: 6; radius: 3; color: TaosStyle.track }
                contentItem: Item {
                    implicitHeight: 6
                    Rectangle {
                        height: parent.height; radius: 3; color: TaosStyle.accent
                        width: parent.width * bar.visualPosition
                        Behavior on width { NumberAnimation { duration: TaosStyle.reduceMotion ? 0 : 250 } }
                    }
                }
            }

            ColumnLayout {
                visible: page.view === "available" && page.up.changes.length > 0
                Layout.fillWidth: true
                spacing: 10
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: TaosStyle.hairline }
                Repeater {
                    model: page.up.changes
                    delegate: ColumnLayout {
                        id: change
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 2
                        Accessible.role: Accessible.ListItem
                        Accessible.name: change.modelData.title
                        Accessible.description: change.modelData.text
                        Txt { Layout.fillWidth: true; text: change.modelData.title; textFormat: Text.PlainText; font.weight: Font.Medium; Accessible.ignored: true }
                        Txt { Layout.fillWidth: true; visible: text.length > 0; text: change.modelData.text; textFormat: Text.PlainText; font.pixelSize: 12; color: TaosStyle.textSecondary; Accessible.ignored: true }
                    }
                }
            }
        }
    }

    Group {
        visible: page.view !== "missing"
        heading: qsTr("This computer")
        SRow {
            settingId: "updates.version"
            Txt { text: page.up.installed; color: TaosStyle.textSecondary; wrapMode: Text.NoWrap; textFormat: Text.PlainText }
        }
        SRow {
            settingId: "updates.goBack"
            visible: page.up.canGoBack
            note: page.confirmBack ? qsTr("Go back to the version before this one (%1)?").arg(page.up.previous) : ""
            unavailable: page.view === "working"
            Btn {
                visible: page.confirmBack
                text: qsTr("Cancel")
                onClicked: page.confirmBack = false
            }
            Btn {
                objectName: "goBackButton"
                text: page.confirmBack ? qsTr("Yes, go back") : qsTr("Go back")
                kind: page.confirmBack ? "danger" : "normal"
                onClicked: {
                    if (!page.confirmBack) { page.confirmBack = true; return }
                    page.confirmBack = false
                    page.up.goBack()
                }
            }
        }
    }

    Group {
        visible: page.up.history.length > 0
        heading: qsTr("History")
        Repeater {
            model: page.up.history
            delegate: Item {
                id: entry
                required property var modelData
                width: parent ? parent.width : 400
                implicitHeight: lines.implicitHeight + 20
                Accessible.role: Accessible.ListItem
                Accessible.name: [entry.modelData.result, entry.modelData.what, entry.modelData.when].join(", ")
                ColumnLayout {
                    id: lines
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 16 }
                    spacing: 2
                    Txt { Layout.fillWidth: true; text: entry.modelData.result; textFormat: Text.PlainText; Accessible.ignored: true }
                    Txt {
                        Layout.fillWidth: true
                        text: entry.modelData.what.length ? qsTr("%1, %2").arg(entry.modelData.when).arg(entry.modelData.what) : entry.modelData.when
                        textFormat: Text.PlainText
                        font.pixelSize: 12
                        color: TaosStyle.textSecondary
                        Accessible.ignored: true
                    }
                }
            }
        }
    }
}
