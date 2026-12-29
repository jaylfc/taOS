// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// One plan of the AI limits panel: the ring, its name, its pace in words, what is left and when that comes back, and
// under them one bar for each of its windows. The mark on a bar is where even use would be now. Nothing here is told
// by colour alone: the words say the same.
Rectangle {
    id: card
    property var plan: null              // a row of Limits.plans
    property bool current: false         // the keyboard is on it
    readonly property string pid: plan ? plan.id : ""

    function ink(level) {
        return level === "bad" ? Theme.danger : level === "warn" ? Theme.attention : level === "old" ? Theme.textSecondary : Theme.accent
    }

    objectName: "limitsPlan:" + pid
    height: body.implicitHeight + 24
    radius: Math.round(14 * Theme.radiusScale)
    color: Theme.hover
    border.width: current ? 2 : 0
    border.color: Theme.focusRing
    activeFocusOnTab: true
    Accessible.role: Accessible.ListItem
    Accessible.name: plan ? plan.spoken : ""
    Accessible.focusable: true

    Column {
        id: body
        x: 16; y: 12
        width: parent.width - 30
        spacing: 8

        Item {
            width: parent.width
            height: Math.max(34, names.implicitHeight, figures.implicitHeight)
            RingGauge {
                objectName: "limitsRing:" + card.pid
                width: 36; height: 36
                anchors.verticalCenter: parent.verticalCenter
                sharp: 2
                strokeW: 3.4
                percent: card.plan ? card.plan.left : 0
                arcColor: card.ink(card.plan ? card.plan.level : "ok")
                Accessible.ignored: true
            }
            Column {
                id: names
                x: 48
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - x - figures.width - 10
                Text {
                    objectName: "limitsName:" + card.pid
                    width: parent.width
                    elide: Text.ElideRight
                    text: card.plan ? card.plan.name : ""
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize + 1
                    font.weight: Font.DemiBold
                    Accessible.ignored: true
                }
                Text {
                    objectName: "limitsStatus:" + card.pid
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: card.plan ? card.plan.pace : ""
                    visible: text !== ""
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize - 1
                    Accessible.ignored: true
                }
            }
            Column {
                id: figures
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                Text {
                    objectName: "limitsLeft:" + card.pid
                    anchors.right: parent.right
                    text: card.plan ? qsTr("%1 % left").arg(card.plan.left) : ""
                    color: Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize + 1
                    font.weight: Font.DemiBold
                    Accessible.ignored: true
                }
                Text {
                    objectName: "limitsReset:" + card.pid
                    anchors.right: parent.right
                    text: card.plan ? card.plan.reset : ""
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize - 1
                    Accessible.ignored: true
                }
            }
        }

        Repeater {
            model: card.plan ? card.plan.windows.length : 0
            delegate: Column {
                id: win
                required property int index
                readonly property var w: card.plan && card.plan.windows[index] ? card.plan.windows[index] : null
                width: body.width
                spacing: 4
                Item {
                    // The age is the named window's figure's, so it stands on that window's line.
                    readonly property bool aged: win.w !== null && win.w.tight
                    width: parent.width
                    height: words.implicitHeight
                    Text {
                        id: words
                        objectName: "limitsWindow:" + card.pid + ":" + (win.w ? win.w.kind : "")
                        width: parent.width - (age.visible ? age.implicitWidth + 8 : 0)
                        elide: Text.ElideRight
                        text: win.w ? win.w.text : ""
                        textFormat: Text.PlainText
                        color: Theme.textSecondary
                        font.family: Theme.fontStack
                        font.pixelSize: Theme.fontSize - 1
                        Accessible.ignored: true   // the card's name says it
                    }
                    Text {
                        id: age
                        objectName: parent.aged ? "limitsAge:" + card.pid : ""
                        visible: parent.aged
                        anchors.right: parent.right
                        text: card.plan ? card.plan.age : ""
                        textFormat: Text.PlainText
                        color: Theme.textSecondary
                        font.family: Theme.fontStack
                        font.pixelSize: Theme.fontSize - 1
                        Accessible.ignored: true
                    }
                }
                Item {
                    id: bar
                    objectName: "limitsBar:" + card.pid + ":" + (win.w ? win.w.kind : "")
                    readonly property int share: win.w ? win.w.left : 0
                    readonly property int even: win.w ? win.w.even : 0
                    readonly property string level: win.w ? win.w.level : "ok"
                    width: parent.width
                    height: 10
                    Accessible.ignored: true
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width
                        height: 6
                        radius: 3
                        color: Theme.pressed
                        Rectangle {
                            width: parent.width * bar.share / 100
                            height: parent.height
                            radius: 3
                            color: card.ink(bar.level)
                        }
                    }
                    Rectangle {   // where even use would be now
                        objectName: "limitsMark:" + card.pid + ":" + (win.w ? win.w.kind : "")
                        x: Math.round((parent.width - width) * bar.even / 100)
                        width: 2
                        height: parent.height
                        radius: 1
                        color: Theme.text
                    }
                }
            }
        }
    }
}
