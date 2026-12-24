// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A question an agent asks, with Reply, a cross and a tick. Nobody may approve words they cannot read: when
// the question and its detail need more than 4 lines, they end in "..." and the tick is replaced by "Open".
// The buttons go under the words when the card is narrow.
Rectangle {
    id: root
    property string question: ""
    property string detail: ""
    property string approveName: qsTr("Approve")
    property string rejectName: qsTr("Reject")
    property bool canReply: true
    property bool narrow: width < 520 || Look.phoneRoom(Window.width)
    readonly property int maxLines: 4
    signal reply()
    signal approve()
    signal reject()
    signal openRequest()

    readonly property real padLeft: narrow ? 16 : 20
    readonly property real buttonsWidth: (canReply ? replyButton.implicitWidth + 8 : 0) + no.implicitWidth + 8 + yes.implicitWidth
    // the width the words have while the tick is there: the measure must not depend on its own answer
    readonly property real askWidth: Math.max(0, width - padLeft - 16 - (narrow ? 0 : 16 + buttonsWidth))
    readonly property int questionLines: question === "" ? 0 : measureQuestion.lineCount
    readonly property int detailLines: detail === "" ? 0 : measureDetail.lineCount
    readonly property bool fits: askWidth > 0 && questionLines + detailLines <= maxLines
    // what a long card shows: the question up to 2 lines (3 when there is no detail), the detail gets the rest
    readonly property int questionShown: fits ? questionLines : Math.min(questionLines, detail === "" ? maxLines : 2)

    implicitWidth: 560
    implicitHeight: narrow ? 16 + words.height + 14 + buttons.height + 16
                           : 16 + Math.max(words.height, buttons.height) + 16
    radius: narrow ? Look.radiusAskNarrow : Look.radiusAsk
    color: Look.surface
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Question: %1").arg(question)
    Accessible.description: detail

    TaosText { id: measureQuestion; visible: false; width: root.askWidth; text: root.question; wrapMode: Text.Wrap
               font: shownQuestion.font }
    TaosText { id: measureDetail; visible: false; width: root.askWidth; text: root.detail; wrapMode: Text.Wrap
               font: shownDetail.font }

    Column {
        id: words
        spacing: 2
        x: root.padLeft
        y: root.narrow ? 16 : (root.height - height) / 2
        width: root.narrow || root.fits ? root.askWidth : root.width - root.padLeft - 16 - 16 - buttons.width
        TaosText {
            id: shownQuestion
            objectName: "askQuestion"
            width: parent.width
            text: root.question
            wrapMode: Text.Wrap
            elide: Text.ElideRight
            maximumLineCount: Math.max(1, root.questionShown)
            font.pixelSize: Look.bodyLarge
            font.weight: Font.DemiBold
        }
        TaosText {
            id: shownDetail
            objectName: "askDetail"
            visible: root.detail !== "" && root.maxLines > root.questionShown
            width: parent.width
            text: root.detail
            wrapMode: Text.Wrap
            elide: Text.ElideRight
            maximumLineCount: Math.max(1, root.maxLines - root.questionShown)
            font.pixelSize: Look.line
            color: Look.textSecondary
        }
    }

    Row {
        id: buttons
        spacing: 8
        x: root.width - width - 16
        y: root.narrow ? 16 + words.height + 14 : (root.height - height) / 2
        PillButton {
            id: replyButton
            objectName: "askReply"
            visible: root.canReply
            big: true
            text: qsTr("Reply")
            accessibleName: qsTr("Reply: %1").arg(root.question)
            onClicked: root.reply()
        }
        RoundButton {
            id: no
            objectName: "askReject"
            glyph: "x"
            accessibleName: root.rejectName
            onClicked: root.reject()
        }
        RoundButton {
            id: yes
            objectName: "askApprove"
            visible: root.fits
            primary: true
            glyph: "check"
            accessibleName: root.approveName
            onClicked: if (root.fits) root.approve()
        }
        PillButton {
            objectName: "askOpen"
            visible: !root.fits
            big: true
            variant: "primary"
            text: qsTr("Open")
            accessibleName: qsTr("Open: %1").arg(root.question)
            onClicked: root.openRequest()
        }
    }
}
