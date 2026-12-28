// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

// The one row of Settings: a label, one short line, the control at the right, and under them anything wide (`below`).
// Title and description come from the catalogue (the words the search finds), so a row only names its setting id.
// A narrow row puts a wide control under the words.
Item {
    id: row
    property string settingId: ""
    property bool linkable: true            // false for a second monitor's rows: only one row answers a deep link
    property string title: settingId.length ? Settings.catalog.title(settingId) : ""
    property string description: settingId.length ? Settings.catalog.description(settingId) : ""
    property string note: ""                // replaces the description
    property string noteTone: "neutral"
    property bool unavailable: false        // dims the row and disables its control
    property bool flat: false               // outside a card: the head of the list under it, its description left out
    property bool divider: y > 0            // a hairline above: between two rows only
    property string glyph: ""               // a glyph before the words
    property color glyphColor: Look.text
    property real glyphStrength: 1
    property color tileColor: "transparent" // a filled square behind the glyph
    property string tileText: ""            // a letter in a quiet square, for an app without artwork
    property url tilePicture: ""
    default property alias control: slot.data
    property alias below: under.data
    readonly property bool targeted: linkable && settingId.length > 0 && Settings.nav.setting === settingId
    readonly property bool stacked: width < 420 && slot.implicitWidth >= 140
    readonly property bool leading: glyph !== "" || tileText !== "" || tilePicture.toString() !== ""
    readonly property string words: note.length ? note : flat ? "" : description
    readonly property int inset: flat ? 4 : 18

    width: parent ? parent.width : 400
    implicitHeight: Math.max(flat ? 36 : 56, body.implicitHeight + (flat ? 4 : 18))
    Accessible.role: Accessible.Grouping
    Accessible.name: title
    Accessible.description: note.length ? note : description

    Rectangle {
        anchors { fill: parent; leftMargin: 6; rightMargin: 6; topMargin: 4; bottomMargin: 4 }
        radius: Look.radiusRow
        color: Look.selection
        opacity: row.targeted ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Look.base } }
    }
    // the column puts the first visible row at its top
    Rectangle {
        visible: !row.flat && row.divider
        x: 18
        width: parent.width - 36
        height: 1
        color: Look.hairline
    }
    ColumnLayout {
        id: body
        x: row.inset
        width: parent.width - 2 * row.inset
        anchors.verticalCenter: parent.verticalCenter
        spacing: 10
        GridLayout {
            Layout.fillWidth: true
            columns: row.stacked ? 1 : 2
            columnSpacing: 14
            rowSpacing: 10
            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                Rectangle {
                    visible: row.leading
                    Layout.preferredWidth: row.tileColor.a > 0 || row.glyph === "" ? 36 : 20
                    Layout.preferredHeight: Layout.preferredWidth
                    radius: Look.radius10
                    color: row.tileColor.a > 0 ? row.tileColor : row.glyph === "" ? Look.control : "transparent"
                    Glyph {
                        anchors.centerIn: parent
                        visible: row.glyph !== ""
                        name: row.glyph
                        size: 20
                        stroke: 2
                        color: row.tileColor.a > 0 ? Look.avatarInk : row.glyphColor
                        opacity: row.glyphStrength
                    }
                    Image {
                        id: art
                        anchors { fill: parent; margins: 4 }
                        source: row.tilePicture
                        sourceSize: Qt.size(64, 64)
                        fillMode: Image.PreserveAspectFit
                        visible: status === Image.Ready
                        asynchronous: true
                    }
                    TaosText {
                        anchors.centerIn: parent
                        visible: row.glyph === "" && !art.visible
                        text: row.tileText
                        font.weight: Font.DemiBold
                        color: Look.textSecondary
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    TaosText {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: row.title
                        wrapMode: Text.Wrap
                        font.pixelSize: row.flat ? Look.title : Look.body
                        font.weight: Font.DemiBold
                        color: row.unavailable ? Look.textTertiary : Look.text
                    }
                    TaosText {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: row.words
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.line
                        color: row.noteTone === "neutral" ? Look.textSecondary : Look.tone(row.noteTone)
                    }
                }
            }
            RowLayout {
                id: slot
                // a control asks this to take the whole line when it stands under the words
                readonly property bool stackedRow: row.stacked
                Layout.fillWidth: row.stacked
                Layout.alignment: row.stacked ? Qt.AlignLeft : Qt.AlignRight | Qt.AlignVCenter
                spacing: 8
                enabled: !row.unavailable
                opacity: row.unavailable ? 0.5 : 1
            }
        }
        Item {
            id: under
            visible: children.length > 0
            Layout.fillWidth: true
            implicitHeight: childrenRect.height
        }
    }
}
