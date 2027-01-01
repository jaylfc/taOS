// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Pick a group for an agent, remove it from its current group, or create a new
// group (with colour) and place the agent in it at once.
FormSheet {
    id: root
    title: qsTr("Add to group")
    boxName: "groupPickerSheet"
    boxWidth: 440

    property var dir: null
    property string agentId: ""
    property string agentTitle: ""
    property int currentGroupId: 0
    property bool creating: false
    property string newColour: "teal"
    property string filterQuery: ""
    readonly property bool touch: Look.phoneRoom(parent ? parent.width : 0) || Look.isCompact(parent ? parent.width : 0)

    readonly property var colours: [
        { key: "red", name: qsTr("Red") },
        { key: "orange", name: qsTr("Orange") },
        { key: "yellow", name: qsTr("Yellow") },
        { key: "green", name: qsTr("Green") },
        { key: "teal", name: qsTr("Teal") },
        { key: "blue", name: qsTr("Blue") },
        { key: "purple", name: qsTr("Purple") },
        { key: "pink", name: qsTr("Pink") },
        { key: "brown", name: qsTr("Brown") },
        { key: "grey", name: qsTr("Grey") }
    ]

    readonly property var filteredGroups: {
        const all = root.dir ? root.dir.groups : []
        const q = root.filterQuery.trim().toLowerCase()
        if (q === "")
            return all
        const out = []
        for (let i = 0; i < all.length; i++) {
            const g = all[i]
            if ((g.name || "").toLowerCase().indexOf(q) >= 0)
                out.push(g)
        }
        return out
    }

    function submitCreate() {
        const name = newNameField.text.trim()
        if (!dir || name === "")
            return
        dir.createGroup(name, newColour, agentId !== "" ? [agentId] : [])
        close()
    }

    onOpened: {
        if (dir)
            dir.clearViewActionError()
        filterQuery = ""
        searchBox.text = ""
        creating = false
        newNameField.text = ""
        newColour = "teal"
        searchBox.forceActiveFocus()
    }

    TaosText {
        Layout.fillWidth: true
        text: root.agentTitle !== "" ? qsTr("Add %1 to group").arg(root.agentTitle) : qsTr("Add to group")
        font.pixelSize: Look.heading
        font.weight: Font.Bold
    }

    TaosField {
        id: searchBox
        objectName: "groupPickerSearch"
        Layout.fillWidth: true
        placeholderText: qsTr("Search groups")
        Accessible.name: qsTr("Search groups")
        onTextChanged: root.filterQuery = text
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: Look.space1
        visible: root.filteredGroups.length > 0
        Repeater {
            model: root.filteredGroups
            delegate: MenuChoice {
                required property var modelData
                objectName: "groupPick_" + modelData.id
                Layout.fillWidth: true
                label: modelData.name
                countText: String(modelData.count || 0)
                on: root.currentGroupId === modelData.id
                onClicked: {
                    if (root.dir && root.agentId !== "")
                        root.dir.addAgentToGroup(root.agentId, modelData.id)
                    root.close()
                }
            }
        }
    }

    TaosText {
        visible: root.filteredGroups.length === 0
        Layout.fillWidth: true
        text: root.dir && root.dir.groups.length > 0 ? qsTr("No groups match.") : qsTr("No groups yet.")
        color: Look.textSecondary
        font.pixelSize: Look.small
    }

    MenuChoice {
        objectName: "groupPickerRemove"
        visible: root.currentGroupId > 0
        Layout.fillWidth: true
        choice: false
        glyph: "minus"
        label: qsTr("Remove from group")
        onClicked: {
            if (root.dir && root.agentId !== "")
                root.dir.removeAgentFromGroup(root.agentId)
            root.close()
        }
    }

    Rectangle {
        Layout.fillWidth: true
        height: 1
        color: Look.hairline
    }

    MenuChoice {
        objectName: "groupPickerCreateToggle"
        visible: !root.creating
        Layout.fillWidth: true
        choice: false
        glyph: "plus"
        label: qsTr("Create group...")
        onClicked: {
            root.creating = true
            newNameField.forceActiveFocus()
        }
    }

    ColumnLayout {
        id: createForm
        objectName: "groupPickerCreateForm"
        visible: root.creating
        Layout.fillWidth: true
        spacing: Look.space2

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosField {
                id: newNameField
                objectName: "newGroupNameField"
                Layout.fillWidth: true
                maximumLength: 24
                placeholderText: qsTr("Group name")
                Accessible.name: qsTr("New group name")
                onAccepted: root.submitCreate()
            }
            PillButton {
                objectName: "newGroupCreateButton"
                big: true
                variant: "primary"
                text: qsTr("Create")
                enabled: newNameField.text.trim() !== ""
                onClicked: root.submitCreate()
            }
        }

        Flow {
            Layout.fillWidth: true
            spacing: Look.space2
            Repeater {
                model: root.colours
                delegate: C.AbstractButton {
                    id: gswatch
                    required property var modelData
                    readonly property bool chosen: root.newColour === modelData.key
                    objectName: "newGroupColour_" + modelData.key
                    implicitWidth: root.touch ? Look.minHit : 28
                    implicitHeight: root.touch ? Look.minHit : 28
                    focusPolicy: Qt.StrongFocus
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: modelData.name
                    Accessible.checked: chosen
                    Accessible.onPressAction: clicked()
                    onClicked: root.newColour = modelData.key
                    background: Item {
                        Rectangle {
                            anchors.centerIn: parent
                            width: root.touch ? 32 : 24
                            height: root.touch ? 32 : 24
                            radius: width / 2
                            color: Look.hue(gswatch.modelData.key)
                            border.width: gswatch.chosen ? 2 : 0
                            border.color: Look.text
                        }
                        Rectangle {
                            anchors.fill: parent
                            radius: width / 2
                            color: "transparent"
                            border.width: gswatch.visualFocus ? 2 : 0
                            border.color: Look.focusRing
                        }
                    }
                }
            }
            PillButton {
                objectName: "newGroupColour_none"
                text: qsTr("None")
                variant: root.newColour === "" ? "tint" : "ghost"
                onClicked: root.newColour = ""
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "groupPickerCancel"
            big: true
            text: qsTr("Close")
            onClicked: root.close()
        }
    }
}
