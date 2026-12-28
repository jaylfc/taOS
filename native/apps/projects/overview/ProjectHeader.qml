// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0
import Taos.Apps 1.0

// Project name and facts at the top of Overview.
Item {
    id: root
    objectName: "overviewHeader"
    property var overview: null
    property var members: []
    implicitHeight: col.implicitHeight

    function sinceText(ts) {
        if (!ts || ts <= 0)
            return qsTr("Date unknown")
        var d = new Date(ts * 1000)
        return Qt.formatDate(d, "d MMM yyyy")
    }
    function shownMembers() {
        var list = root.members || []
        return list.slice(0, 5)
    }
    function extraCount() {
        var list = root.members || []
        return Math.max(0, list.length - 5)
    }

    ColumnLayout {
        id: col
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Look.space2

        TaosText {
            objectName: "overviewName"
            text: root.overview && root.overview.name !== "" ? root.overview.name : qsTr("Project")
            color: Look.text
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            Layout.fillWidth: true
            wrapMode: Text.Wrap
        }
        TaosText {
            objectName: "overviewDescription"
            visible: text !== ""
            text: root.overview ? root.overview.description : ""
            color: Look.textSecondary
            font.pixelSize: Look.body
            Layout.fillWidth: true
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space4
            TaosText {
                objectName: "overviewLead"
                text: {
                    if (!root.overview || root.overview.lead === "")
                        return qsTr("Lead: not set")
                    if (root.overview.leadName !== "")
                        return qsTr("Lead: %1").arg(root.overview.leadName)
                    return root.overview.namesKnown ? qsTr("Lead: unknown") : ""
                }
                color: Look.textSecondary
                font.pixelSize: Look.small
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            TaosText {
                objectName: "overviewSince"
                text: qsTr("Since %1").arg(root.sinceText(root.overview ? root.overview.createdAt : 0))
                color: Look.textSecondary
                font.pixelSize: Look.small
                horizontalAlignment: Text.AlignRight
            }
        }
        RowLayout {
            id: faces
            objectName: "overviewFaces"
            Layout.fillWidth: true
            spacing: Look.space2
            visible: (root.members || []).length > 0
            Repeater {
                model: root.shownMembers()
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    objectName: "overviewFace-" + index
                    width: 28
                    height: 28
                    radius: 14
                    color: Look.card
                    border.color: Look.hairline
                    border.width: 1
                    Accessible.role: Accessible.StaticText
                    Accessible.name: String(modelData && modelData.name ? modelData.name : modelData)
                    TaosText {
                        anchors.centerIn: parent
                        text: {
                            var n = String(modelData && modelData.name ? modelData.name : modelData || "?")
                            return n.length > 0 ? n.charAt(0).toUpperCase() : "?"
                        }
                        color: Look.text
                        font.pixelSize: Look.small
                        Accessible.ignored: true
                    }
                }
            }
            TaosText {
                objectName: "overviewFaceMore"
                visible: root.extraCount() > 0
                text: qsTr("+%1").arg(root.extraCount())
                color: Look.textSecondary
                font.pixelSize: Look.small
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("%1 more members").arg(root.extraCount())
            }
        }
    }
}
