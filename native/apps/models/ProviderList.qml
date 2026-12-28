// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The side column: the providers in their three groups. A list already read stays
// while the next one is asked for.
SideList {
    id: root
    objectName: "providerList"
    property var engine
    property var groupsModel: engine.groups
    property string listTitle: qsTr("Cloud services")
    readonly property bool compact: Look.isCompact(Window.width)
    signal addAsked()

    title: listTitle
    actionGlyph: engine.admin ? "plus" : ""
    actionName: qsTr("Add a service")
    searchName: qsTr("Search services")
    searchObjectName: "providerSearch"
    onQueryChanged: engine.query = query
    onAction: addAsked()
    Component.onCompleted: query = engine.query

    TaosText {
        objectName: "checking"
        Layout.leftMargin: 10
        visible: root.engine.loaded && root.engine.loading
        text: qsTr("Checking...")
        font.pixelSize: Look.small
        color: Look.textTertiary
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    NoteCard {
        objectName: "listStale"
        Layout.fillWidth: true
        visible: root.engine.loaded && root.engine.errorText !== ""
        tone: "warning"
        glyph: "wifi-off"
        title: qsTr("This list may be old")
        detail: root.engine.errorText
        buttonText: qsTr("Try again")
        onPressed: root.engine.refresh()
    }
    NoteCard {
        objectName: "listNotice"
        Layout.fillWidth: true
        visible: root.compact && root.engine.selected === "" && root.engine.notice !== ""
        tone: "success"
        glyph: "check-circle"
        title: root.engine.notice
    }

    ColumnLayout {
        objectName: "listSkeleton"
        Layout.fillWidth: true
        visible: !root.engine.loaded && root.engine.errorText === ""
        spacing: Look.space2
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Asking every provider. This can take a little while.")
        TaosText {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            text: qsTr("Asking every provider...")
            wrapMode: Text.Wrap
            font.pixelSize: Look.small
            color: Look.textTertiary
        }
        Repeater {
            model: 5
            Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 48; radius: Look.radiusRow }
        }
    }
    EmptyState {
        objectName: "loadError"
        Layout.fillWidth: true
        visible: !root.engine.loaded && root.engine.errorText !== ""
        tone: "danger"
        glyph: "wifi-off"
        title: qsTr("The list could not be read")
        detail: root.engine.errorText
    }
    PillButton {
        objectName: "retry"
        Layout.alignment: Qt.AlignHCenter
        visible: !root.engine.loaded && root.engine.errorText !== ""
        big: true
        glyph: "refresh"
        text: qsTr("Try again")
        onClicked: root.engine.refresh()
    }
    EmptyState {
        objectName: "emptyProviders"
        Layout.fillWidth: true
        visible: root.engine.loaded && root.groupsModel.length === 0
        glyph: "plug"
        title: root.engine.count === 0 ? qsTr("No service yet") : qsTr("Nothing found")
        detail: root.engine.count > 0 ? ""
                : root.engine.admin ? qsTr("Add a service or an engine so agents have models to use.")
                                    : qsTr("An administrator can add one.")
    }

    Flickable { // no scroll bar over the rows, as in the other side columns
        id: scroll
        objectName: "providerScroll"
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentHeight: rows.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        ColumnLayout {
            id: rows
            width: scroll.width
            spacing: 2
            Repeater {
                model: root.groupsModel
                ColumnLayout {
                    id: group
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        Layout.leftMargin: 10
                        Layout.topMargin: Look.space2
                        Layout.bottomMargin: Look.space1
                        text: group.modelData.title
                        font.pixelSize: Look.line
                        font.weight: Font.DemiBold
                        color: Look.textSecondary
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    Repeater {
                        model: group.modelData.rows
                        ProviderRow {
                            required property var modelData
                            objectName: "provider_" + modelData.name
                            Layout.fillWidth: true
                            row: modelData
                            compact: root.compact
                            selected: !root.compact && root.engine.selected === modelData.name
                            onClicked: root.engine.select(modelData.name)
                        }
                    }
                }
            }
        }
    }
}
