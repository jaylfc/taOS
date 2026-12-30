// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// The Calculator. It asks the controller for nothing, so it works signed out. Wide: the history beside the
// keypad. Narrow: the keypad alone, the history one press away. Start arguments, for people and agents alike:
//   --paste <number or calculation>   --keys <0-9 . + - * / = % C B N>   --page history
TaosWindow {
    id: win
    objectName: "calculatorWindow"
    width: 360
    height: 560
    minimumWidth: 320
    minimumHeight: 460
    title: qsTr("Calculator")

    readonly property bool compact: Look.isCompact(width)
    property bool historyOpen: false
    readonly property bool historyPage: compact && historyOpen
    onCompactChanged: if (!compact) historyOpen = false

    CalcEngine {
        id: calc
        objectName: "calculator"
        onAnnounce: (words) => keys.Accessible.announce(words, Accessible.Polite)
    }

    function arg(args, key) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === key && i + 1 < args.length)
                return args[i + 1]
            if (args[i].indexOf(key + "=") === 0)
                return args[i].substring(key.length + 1)
        }
        return ""
    }
    function follow(args) {
        if (arg(args, "--paste") !== "")
            calc.paste(arg(args, "--paste"))
        calc.run(arg(args, "--keys"))
        historyOpen = compact && arg(args, "--page") === "history"
    }
    Component.onCompleted: follow(Taos.arguments)
    Connections {
        target: Taos
        function onActivated(args) { win.follow(args) }
    }

    function showHistory(open) {
        historyOpen = open
        keys.forceActiveFocus()
    }

    FocusScope {
        id: keys
        objectName: "calculatorKeys"
        anchors.fill: parent
        focus: true
        Accessible.role: Accessible.Grouping
        Accessible.name: qsTr("Calculator")
        // whatever has the focus, typing works: a key on screen takes Space, Enter is always equals
        Keys.onPressed: (event) => {
            if (win.historyPage) {
                if (event.key === Qt.Key_Escape) {
                    event.accepted = true
                    win.showHistory(false)
                } else if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab
                           || event.key === Qt.Key_Up || event.key === Qt.Key_Down
                           || event.key === Qt.Key_Left || event.key === Qt.Key_Right
                           || event.key === Qt.Key_Home || event.key === Qt.Key_End
                           || event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown) {
                    event.accepted = false
                } else {
                    event.accepted = true
                }
                return
            }
            event.accepted = true
            if (event.modifiers & (Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier)) {
                if (event.matches(StandardKey.Copy))
                    calc.copy()
                else if (event.matches(StandardKey.Paste))
                    calc.pasteClipboard()
                else
                    event.accepted = false
                return
            }
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                if (!event.isAutoRepeat)
                    calc.press("=")
            } else if (event.key === Qt.Key_Escape) {
                if (win.historyPage)
                    win.showHistory(false)
                else
                    calc.press("C")
            } else if (event.key === Qt.Key_Backspace) {
                calc.press("B")
            } else if (event.key === Qt.Key_Delete) {
                calc.press("C")
            } else if (event.key === Qt.Key_F9) {
                calc.press("N")
            } else if (event.text === ",") {
                calc.press(".")
            } else if (event.text === "x") {
                calc.press("*")
            } else if (event.text.length === 1 && "0123456789.+-*/=%".indexOf(event.text) >= 0) {
                calc.press(event.text)
            } else {
                event.accepted = false
            }
        }

        HistoryList {
            id: historyList
            objectName: "historyList"
            visible: !win.compact || win.historyOpen
            width: win.compact ? parent.width : Look.sideWidth
            height: parent.height
            engine: calc
            closable: win.compact
            onClose: win.showHistory(false)
            onUsed: if (win.compact) win.showHistory(false)
        }

        Item {
            id: pane
            objectName: "calculatorPane"
            visible: !win.historyPage
            x: win.compact ? 0 : Look.sideWidth
            width: parent.width - x
            height: parent.height

            // the column of the calculator: all of a narrow window, no wider than a hand in a wide one
            Item {
                id: column
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(parent.width, Math.max(560, parent.height * 0.7)) - 2 * Look.space3
                height: Math.min(parent.height - 2 * Look.space3, 1100)
                // kept above the keys for the history button, the calculation, its result and the notice
                readonly property real head: (win.compact ? historyButton.height + Look.space1 : 0)
                                             + noticeLine.height + 144

                RoundButton {
                    id: historyButton
                    objectName: "historyButton"
                    visible: win.compact
                    anchors.left: parent.left
                    anchors.top: parent.top
                    glyph: "history"
                    accessibleName: qsTr("History")
                    onClicked: win.showHistory(true)
                }
                Display {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.topMargin: win.compact ? historyButton.height + Look.space1 : 0
                    anchors.bottom: noticeLine.top
                    engine: calc
                }
                TaosText {
                    id: noticeLine
                    objectName: "noticeText"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: keypad.top
                    height: Look.space5
                    horizontalAlignment: Text.AlignRight
                    text: calc.notice
                    color: Look.danger
                    Accessible.ignored: text === ""
                    Accessible.role: Accessible.AlertMessage
                    Accessible.name: text
                }
                Keypad {
                    id: keypad
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: Math.max(5 * Look.minHit + 4 * Look.space2,
                                     Math.min(Math.round(parent.height * 0.68), parent.height - column.head,
                                              5 * 128 + 4 * Look.space2))
                    onPressed: (key) => calc.press(key)
                }
            }
        }
    }
}
