// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0
import Taos.Store 1.0

// Settings > Apps: every app on this device. Web apps (open, rename, clone with the sign-in, clear data, remove),
// container apps (listed from the controller; removed in the Store) and taOS's own apps.
PageFrame {
    id: page
    sectionId: "apps"

    AppsOverview {
        id: ov
        objectName: "appsOverview"
        active: page.visible
    }
    readonly property var web: ov.revision >= 0 ? ov.webInstances : []
    readonly property var containers: ov.revision >= 0 ? ov.containers : []
    readonly property var taosApps: ov.revision >= 0 ? ov.native : []
    property string toast: ""
    Connections {
        target: ov.webapps()
        function onFinished(op, ok, id, text, code) { page.toast = text; toastTimer.restart(); Settings.announce(page, text) }
    }
    Timer { id: toastTimer; interval: 4500; onTriggered: page.toast = "" }

    Note {
        objectName: "noBrowser"
        tone: "warning"
        alert: true
        text: ov.browserAvailable ? "" : ov.browserText !== "" ? ov.browserText : qsTr("No browser engine installed. Web apps need Chromium.")
    }
    Note { objectName: "appsToast"; alert: true; text: page.toast }

    SettingGroup {
        settingId: "apps.web"
        heading: qsTr("Web apps")
        footnote: qsTr("Each web app keeps its own storage and sign-in. Clear data signs it out; Remove deletes it.")
        Repeater {
            model: page.web
            delegate: WebAppRow { required property var modelData; overview: ov; inst: modelData }
        }
        SettingRow {
            visible: page.web.length === 0
            title: qsTr("No web apps yet.")
            PillButton { objectName: "openStoreWeb"; big: true; text: qsTr("Add in the Store"); onClicked: ov.openStore("webapps") }
        }
    }

    SettingGroup {
        settingId: "apps.containers"
        heading: qsTr("Container apps")
        footnote: qsTr("Installed on the controller. Open the Store to update or remove them.")
        Repeater {
            model: page.containers
            delegate: SettingRow {
                required property var modelData
                objectName: "container-" + modelData.id
                title: modelData.name
                description: modelData.subtitle
                tileText: modelData.letter
                Accessible.role: Accessible.ListItem
                Accessible.name: modelData.name + ", " + modelData.subtitle
                PillButton {
                    big: true
                    text: qsTr("Manage in Store")
                    accessibleName: qsTr("Manage %1 in the Store").arg(modelData.name)
                    onClicked: ov.openInStore(modelData.id)
                }
            }
        }
        Item {
            visible: page.containers.length === 0
            width: parent.width; height: Math.max(56, containersEmpty.implicitHeight + 24)
            BodyText {
                id: containersEmpty
                objectName: "containersEmpty"
                x: 18; width: parent.width - 36
                anchors.verticalCenter: parent.verticalCenter
                text: ov.containersError !== "" ? ov.containersError : ov.containersLoaded ? qsTr("No container apps are installed.") : qsTr("Loading from the controller.")
                color: ov.containersError !== "" ? Look.danger : Look.textSecondary
            }
        }
    }

    // Plugins you installed (from the Store or taos-plugins): switch one off, or remove it and its data.
    SettingGroup {
        id: pluginsGroup
        objectName: "settingsPlugins"
        heading: qsTr("Plugins")
        visible: Settings.plugins.installed.length > 0
        Repeater {
            model: Settings.plugins.installed
            delegate: SettingRow {
                required property var modelData
                required property int index
                settingId: index === 0 ? "apps.plugins" : ""

                title: modelData.name
                note: modelData.notice.length > 0 ? modelData.notice
                      : qsTr("Version %1%2").arg(modelData.version).arg(modelData.signature === "local" ? qsTr(", not signed") : "")
                TaosSwitch {
                    label: qsTr("%1 on").arg(modelData.name)
                    checked: modelData.switchedOn && modelData.notice.length === 0
                    onFlipped: (on) => Settings.plugins.setEnabled(modelData.id, on)
                }
                PillButton { big: true; text: qsTr("Remove"); danger: true; onClicked: Settings.plugins.remove(modelData.id) }
            }
        }
    }
    SettingGroup {
        settingId: "apps.native"
        heading: qsTr("taOS apps")
        Repeater {
            model: page.taosApps
            delegate: SettingRow {
                required property var modelData
                objectName: "native-" + modelData.id
                title: modelData.name
                description: modelData.comment
                tileText: modelData.letter
                Accessible.role: Accessible.ListItem
                Accessible.name: modelData.name + ", " + modelData.comment
                BodyText { text: qsTr("Part of taOS"); font.pixelSize: Look.small; color: Look.textTertiary; wrapMode: Text.NoWrap }
                PillButton {
                    big: true
                    text: qsTr("Open")
                    enabled: modelData.canOpen
                    accessibleName: qsTr("Open %1").arg(modelData.name)
                    onClicked: ov.openNative(modelData.id)
                }
            }
        }
        SettingRow {
            visible: page.taosApps.length === 0
            title: qsTr("No taOS apps were found on this device.")
        }
    }
}
