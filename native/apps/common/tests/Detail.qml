// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The second phone of Phone.png: who, the question, and the two big buttons.
Column {
    padding: 20
    spacing: 20
    readonly property real inner: width - 40
    RowLayout {
        width: parent.inner
        spacing: 8
        RoundButton { glyph: "chevron-left"; accessibleName: "Back to Agents" }
        Item { Layout.fillWidth: true }
        RoundButton { glyph: "folder"; accessibleName: "Organise" }
        RoundButton { glyph: "more"; accessibleName: "More" }
    }
    Row {
        spacing: 14
        Avatar { filled: true; size: 64; glyph: "code"; agentColor: Look.fillHue("blue") }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            TaosText { text: "Phone"; font.pixelSize: Look.pageTitle; font.weight: Font.Bold }
            TaosText { text: "Waiting for your answer"; color: Look.textSecondary }
        }
    }
    AskCard {
        width: parent.inner
        question: "Can I restart your phone tonight?"
        detail: "It takes about two minutes. Nothing is deleted."
    }
    RowLayout {
        width: parent.inner
        spacing: 8
        PillButton { Layout.fillWidth: true; big: true; variant: "primary"; glyph: "message"; text: "Message" }
        PillButton { Layout.fillWidth: true; big: true; glyph: "terminal"; text: "Session" }
    }
}
