// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import "Words.js" as Words

// The top of an app's page: large icon, name, its line, how well it runs here, Get and the project's page at the
// right, then the cover. Where the width is short the actions go under the words.
ColumnLayout {
    id: root
    property var engine
    property var entry: ({})
    property string pick: ""
    readonly property bool narrow: width < Look.storeHeadSplit
    readonly property string name: entry.name ? entry.name : ""
    readonly property string site: entry.homepage ? entry.homepage : ""
    readonly property url cover: entry.coverUrl ? entry.coverUrl : ""
    spacing: Look.space5

    GridLayout {
        Layout.fillWidth: true
        columns: root.narrow ? 1 : 2
        columnSpacing: Look.space5; rowSpacing: Look.space4
        RowLayout {
            Layout.fillWidth: true
            spacing: root.narrow ? Look.space4 : Look.space5 - Look.space1
            AppTile {
                size: root.narrow ? Look.storeAppIconNarrow : Look.storeAppIcon
                Layout.alignment: Qt.AlignTop
                plate: true
                name: root.name
                letter: root.entry.letter ? root.entry.letter : ""
                iconUrl: root.entry.iconUrl ? root.entry.iconUrl : ""
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space1
                TaosText {
                    Layout.fillWidth: true; text: root.name; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                    font.pixelSize: root.narrow ? Look.pageTitle : Look.storeAppName; font.weight: Font.Bold
                    Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                }
                TaosText {
                    objectName: "appLine"
                    Layout.fillWidth: true; text: Words.line(root.entry); elide: Text.ElideRight
                    font.pixelSize: Look.bodyLarge; color: Look.textSecondary
                }
                Flow {
                    Layout.fillWidth: true
                    Layout.topMargin: 2
                    spacing: Look.space3
                    Row {
                        objectName: "fitLine"
                        visible: !!root.entry.fit
                        spacing: 6
                        readonly property color ink: root.entry.fit === "green" ? Look.success : root.entry.fit === "yellow" ? Look.warning : Look.danger
                        Glyph { anchors.verticalCenter: parent.verticalCenter; name: root.entry.fit === "green" ? "check-circle" : "alert"
                                size: 16; stroke: 2.2; color: parent.ink }
                        TaosText { anchors.verticalCenter: parent.verticalCenter; text: root.entry.fitText ? root.entry.fitText : ""
                                   font.pixelSize: Look.line; font.weight: Font.DemiBold; color: parent.ink
                                   Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text }
                    }
                    Chip { visible: root.entry.needsDocker === true; text: qsTr("Needs Docker"); tone: "warning"; glyph: "alert" }
                    Chip { visible: root.entry.installed === true && root.entry.kind !== "webapp"; text: qsTr("Installed"); tone: "success"; glyph: "check" }
                    Chip { visible: root.entry.updateAvailable === true; text: qsTr("Update available"); tone: "accent" }
                }
            }
        }
        RowLayout {
            Layout.alignment: root.narrow ? Qt.AlignLeft : Qt.AlignRight | Qt.AlignVCenter
            spacing: Look.space3
            GetButton { engine: root.engine; entry: root.entry; compact: false; prominent: true; large: true; showRemove: true
                        pick: root.pick; hideReview: true }
            RoundButton {
                objectName: "projectPage"
                visible: root.site !== ""
                size: Look.minHit
                glyph: "external"
                accessibleName: qsTr("Project website of %1").arg(root.name)
                onClicked: Qt.openUrlExternally(root.site)
            }
        }
    }

    CoverArt {
        objectName: "appCover"
        visible: String(root.cover) !== ""
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(Look.storeAppCover, Math.round(width * 9 / 16))
        source: root.cover
        name: root.name
        radius: Look.storeAppCoverRadius
        backdrop: Look.ground
        roundBottom: true
        fromTop: true
    }
}
