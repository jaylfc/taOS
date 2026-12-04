// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// Settings > Default apps: which app opens each kind of link and file. Only installed apps that declare a type are
// offered, each with the app group it lives in ("My apps" is the default group; "This computer" is taOS itself and
// the apps installed on the device). Every row can ask every time, and every row can go back to "ask the first time".
PageBase {
    id: page
    sectionId: "defaults"
    readonly property var da: Settings.defaults
    readonly property bool compact: width < 560
    Component.onCompleted: da.refresh()
    onVisibleChanged: if (visible) da.refresh()

    Txt {
        width: parent.width
        text: qsTr("Choose the app that opens each kind of link and file. A link that no app has been chosen for asks you once, and remembers your answer.")
        color: TaosStyle.textSecondary
        font.pixelSize: 13
    }
    Txt {
        width: parent.width
        visible: page.da.error.length > 0
        objectName: "defaultsError"
        text: page.da.error
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }

    Group {
        heading: qsTr("Open with")
        Repeater {
            model: page.da.kinds
            delegate: DefaultRow {
                required property var modelData
                settingId: "defaults." + modelData.kind
                title: modelData.label
                description: Settings.catalog.description("defaults." + modelData.kind)
                entry: modelData
                compact: page.compact
                onChosen: (v) => page.da.set(modelData.kind, v)
                onFindApp: page.da.openStore()
            }
        }
    }

    Group {
        heading: qsTr("Browser for each app group")
        footnote: qsTr("A group can keep its own browser, for example a work group with its own sign-ins. \"Same as everywhere\" follows the web browser above.")
        visible: page.da.groupBrowsers.length > 1
        Repeater {
            model: page.da.groupBrowsers
            delegate: DefaultRow {
                required property var modelData
                required property int index
                settingId: index === 0 ? "defaults.groups" : ""
                title: modelData.label
                description: modelData.group === "default" ? qsTr("The default app group") : qsTr("App group %1").arg(modelData.group)
                entry: ({ mode: modelData.current.length ? "app" : "unset", current: modelData.current, candidates: modelData.candidates })
                unsetLabel: qsTr("Same as everywhere")
                compact: page.compact
                onChosen: (v) => page.da.set("browser", v, modelData.group)
                onFindApp: page.da.openStore()
            }
        }
    }

    Group {
        heading: qsTr("Sign-in and other links")
        footnote: qsTr("When a browser in one app group finishes a sign-in, the link goes back to the app that asked, even if that app lives in another group.")
        visible: page.da.schemes.length > 0
        Repeater {
            model: page.da.schemes
            delegate: DefaultRow {
                required property var modelData
                required property int index
                settingId: index === 0 ? "defaults.schemes" : ""
                title: modelData.scheme + "://"
                description: modelData.candidates.length > 1 ? qsTr("More than one app opens these links.") : ""
                entry: modelData
                unsetLabel: modelData.candidates.length > 1 ? qsTr("Not chosen yet: ask the first time") : qsTr("Automatic")
                compact: page.compact
                onChosen: (v) => page.da.setScheme(modelData.scheme, v)
            }
        }
    }

    Item {
        width: parent.width
        height: 44
        Btn {
            objectName: "resetAll"
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            kind: "danger"
            text: qsTr("Reset all default apps")
            enabled: page.da.anyChosen
            onClicked: page.da.resetAll()
        }
    }
}
