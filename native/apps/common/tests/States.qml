// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0

// Every part in its states. One column on a phone, two on a desktop.
Item {
    id: page
    readonly property bool wide: !Look.isCompact(width)
    readonly property real column: wide ? (width - 72) / 2 : width - 32

    readonly property string picture: {
        const a = Taos.arguments.filter(function (s) { return s.indexOf("--picture=") === 0 })
        return a.length ? "file://" + a[0].slice(10) : ""
    }

    component Head: TaosText { width: parent.width; wrapMode: Text.Wrap; font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary }

    Flickable {
        anchors.fill: parent
        contentHeight: flow.height + 32
        Flow {
            id: flow
            x: page.wide ? 24 : 16; y: 16
            width: parent.width - 2 * x
            spacing: 24
            Column {
                width: page.column
                spacing: 10
                Head { text: "Avatar: 32, 38, 40, 44, 64; offline; picture; the old quiet one" }
                Flow {
                    width: parent.width
                    spacing: 8
                    Repeater {
                        model: [32, 38, 40, 44, 64]
                        Avatar { required property int modelData; required property int index; filled: true; size: modelData
                                 key: "agt_" + index; glyph: index % 2 ? "code" : "bot" }
                    }
                    Avatar { filled: true; size: 44; offline: true; key: "agt_9" }
                    Avatar { filled: true; size: 44; name: "Stanley"; picture: page.picture }
                    Avatar { name: "Stanley"; size: 24 }
                }
                Head { text: "PersonRow: normal, selected, keyboard focus, count, dot, offline, disabled, long" }
                PersonRow { width: parent.width; name: "Kilo Build 1"; status: "Writing tests"; time: "now"; glyph: "bot" }
                PersonRow { width: parent.width; name: "Phone"; status: "Wants to know something"; time: "2 min"; selected: true
                            attention: true; dot: true; glyph: "code"; labels: [{text: "devices", tone: "teal"}] }
                PersonRow { width: parent.width; name: "Slate"; status: "Building the new version"; time: "now"; glyph: "code"
                            Component.onCompleted: forceActiveFocus(Qt.TabFocusReason) }
                PersonRow { width: parent.width; name: "Home"; status: "You: dinner at eight"; time: "1 d"; newCount: 3; glyph: "users" }
                PersonRow { width: parent.width; name: "Grok Build 1"; status: "Offline since yesterday"; time: "1 d"; offline: true }
                PersonRow { width: parent.width; name: "Stanley"; status: "Cannot be chosen"; time: "6 h"; enabled: false }
                PersonRow { width: parent.width; name: "The agent with the longest name anybody ever gave one"
                            status: "A status that goes on and on, far past the end of the row"; time: "12 min"; newCount: 140
                            labels: [{text: "devices", tone: "teal"}, {text: "leads", tone: "purple"}] }
                Head { text: "GroupHeader: open, closed" }
                GroupHeader { width: parent.width; title: "Coding team"; count: 4; groupColor: Look.hue("blue") }
                GroupHeader { width: parent.width; title: "A group whose name is far too long to fit in one line of the side column"
                              count: 128; open: false; groupColor: Look.hue("orange") }
            }
            Column {
                width: page.column
                spacing: 10
                Head { text: "PillButton: quiet, primary, outline, with icon, disabled" }
                Flow {
                    width: parent.width
                    spacing: 8
                    PillButton { big: true; text: "Reply" }
                    PillButton { big: true; variant: "primary"; text: "Send answer" }
                    PillButton { big: true; variant: "outline"; text: "Later" }
                    PillButton { big: true; glyph: "terminal"; text: "Session" }
                    PillButton { big: true; text: "Reply"; enabled: false }
                    PillButton { big: true; variant: "primary"; text: "Send answer"; enabled: false }
                    TaosButton { text: "Create"; variant: "primary"; enabled: false }
                    TaosButton { text: "Cancel"; enabled: false }
                }
                Head { text: "RoundButton: quiet, primary, disabled, keyboard focus" }
                Flow {
                    width: parent.width
                    spacing: 8
                    RoundButton { glyph: "plus"; accessibleName: "New agent" }
                    RoundButton { glyph: "x"; accessibleName: "Reject" }
                    RoundButton { glyph: "check"; primary: true; accessibleName: "Approve" }
                    RoundButton { glyph: "more"; accessibleName: "More" }
                    RoundButton { glyph: "check"; primary: true; enabled: false; accessibleName: "Approve" }
                    RoundButton { glyph: "tag"; accessibleName: "Labels"; focusPolicy: Qt.StrongFocus
                                  // the wide page shows the ring on a row, the phone page on this button
                                  Component.onCompleted: if (!page.wide) Qt.callLater(function () { forceActiveFocus(Qt.TabFocusReason) }) }
                }
                Head { text: "SearchField: empty, with words" }
                SearchField { width: parent.width }
                SearchField { width: parent.width; text: "garden" }
                Head { text: "AskCard: short, too long to approve" }
                AskCard { width: parent.width; question: "Can I restart your phone tonight?"
                          detail: "It takes about two minutes. Nothing is deleted." }
                AskCard { width: parent.width; question: "Can I delete the old backups on the home server, all seven folders of them, including the ones from before the move?"
                          detail: "They take 41 GB. The photos from the summer, both copies of the shopping list, the recordings and the notes about the garden are in them, and none of those has been opened this year. This cannot be undone once it is done, and the newer copies only go back to March." }
            }
        }
    }
}
