// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Add a provider: choose what it is, then its key and name. The key leaves the
// field as soon as it is sent.
FormSheet {
    id: root
    objectName: "addSheet"
    property var engine
    property string step: "pick"     // pick | programs | form
    property var choice: ({})
    property string answer: ""       // what the address test said
    readonly property bool program: choice.program === true

    boxWidth: step === "form" ? 480 : 620
    busy: engine.busy === "add"
    title: step === "form" ? choice.title || "" : step === "programs" ? qsTr("A program in your network")
                                                                     : qsTr("Add a provider")

    function start(type) {
        engine.clearMessages()
        step = "pick"
        if (type !== "") {
            const c = engine.choices
            const all = c.services.concat([c.other], c.programs)
            const found = all.filter(x => x.type === type)
            if (found.length > 0)
                pick(found[0], c.programs.indexOf(found[0]) >= 0)
        }
        open()
    }
    function pick(c, isProgram) {
        choice = Object.assign({ program: isProgram }, c)
        step = "form"
        key.clear()
        name.text = choice.name
        address.text = choice.url
        answer = ""
        ask()
    }
    function ask() {
        answer = ""
        engine.probe(choice.type, address.text)
    }
    function submit() {
        if (busy || name.text.trim() === "")
            return
        engine.add({ type: choice.type, name: name.text, url: address.text }, key.text)
        key.clear()
    }
    // what went well stays said on the page; a problem left in the sheet goes with it
    onClosed: { key.clear(); if (engine.actionError !== "") engine.clearMessages() }

    Connections {
        target: root.engine
        function onDone(op, ok) { if (op === "add" && ok) root.close() }
        function onProbed(url, reachable) {
            if (root.step === "form" && url === address.text)
                root.answer = reachable ? "yes" : "no"
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        RoundButton {
            objectName: "sheetBack"
            visible: root.step !== "pick"
            glyph: "arrow-left"
            accessibleName: qsTr("Back")
            enabled: !root.busy
            onClicked: root.step = root.step === "form" && root.program ? "programs" : "pick"
        }
        ProviderMark { visible: root.step === "form"; mark: root.choice.mark || ({}); size: 40 }
        TaosText {
            Layout.fillWidth: true
            text: root.title
            elide: Text.ElideRight
            font.pixelSize: Look.heading
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        RoundButton {
            objectName: "sheetClose"
            glyph: "x"
            accessibleName: qsTr("Close")
            enabled: !root.busy
            onClicked: root.dismiss()
        }
    }

    component Choice: C.AbstractButton {
        id: card
        property var item: ({})
        property string glyph: ""
        TouchTarget {}
        Layout.fillWidth: true
        implicitHeight: 68
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        Accessible.role: Accessible.Button
        Accessible.name: item.title + ", " + item.detail
        Accessible.onPressAction: clicked()
        Keys.onReturnPressed: clicked()
        background: Rectangle {
            radius: Look.radiusRow
            // the sheet itself is the card colour: the choices stand one step above it
            color: card.down ? Qt.tint(Look.control, Look.pressed) : card.hovered ? Qt.tint(Look.control, Look.hover) : Look.control
            border.width: card.visualFocus ? 2 : 0
            border.color: Look.focusRing
        }
        contentItem: RowLayout {
            spacing: Look.space3
            ProviderMark { visible: card.glyph === ""; Layout.leftMargin: 14; mark: card.item.mark || ({}); size: 40 }
            Glyph { visible: card.glyph !== ""; Layout.leftMargin: 18; name: card.glyph; size: 20; color: Look.textSecondary }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                TaosText { Layout.fillWidth: true; text: card.item.title || ""; elide: Text.ElideRight; font.weight: Font.DemiBold }
                TaosText {
                    Layout.fillWidth: true
                    text: card.item.detail || ""
                    elide: Text.ElideRight
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                }
            }
            Glyph { visible: card.glyph !== ""; Layout.rightMargin: 14; name: "chevron-right"; size: 16; color: Look.textTertiary }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }

    GridLayout {
        Layout.fillWidth: true
        visible: root.step === "pick"
        columns: root.compactLayout ? 1 : 2
        rowSpacing: Look.space3
        columnSpacing: Look.space3
        uniformCellWidths: true
        Repeater {
            model: root.engine.choices.services || []
            Choice {
                required property var modelData
                objectName: "service_" + modelData.type
                item: modelData
                onClicked: root.pick(modelData, false)
            }
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: root.step === "pick"
        spacing: Look.space2
        Choice {
            objectName: "otherService"
            glyph: "globe"
            item: ({ title: qsTr("Another online service"), detail: qsTr("Anything that speaks the OpenAI language") })
            onClicked: root.pick(Object.assign({}, root.engine.choices.other, { title: qsTr("Another online service") }), false)
        }
        Choice {
            objectName: "ownProgram"
            glyph: "server"
            item: ({ title: qsTr("A program in your network"), detail: qsTr("Ollama, llama.cpp, vLLM and others") })
            onClicked: root.step = "programs"
        }
        TaosText {
            Layout.fillWidth: true
            text: qsTr("Machines in your cluster appear here by themselves.")
            wrapMode: Text.Wrap
            font.pixelSize: Look.line
            color: Look.textSecondary
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: root.step === "programs"
        spacing: Look.space2
        Repeater {
            model: root.engine.choices.programs || []
            Choice {
                required property var modelData
                objectName: "program_" + modelData.type
                glyph: "cpu"
                item: ({ title: modelData.title, detail: modelData.url !== "" ? modelData.url : qsTr("Enter its address") })
                onClicked: root.pick(modelData, true)
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.step === "form"
        spacing: Look.space3
        FormField {
            Layout.fillWidth: true
            visible: root.program || root.choice.url === ""
            label: qsTr("Address")
            TaosField {
                id: address
                objectName: "addAddress"
                Layout.fillWidth: true
                implicitHeight: Look.minHit
                accessibleName: qsTr("Address")
                enabled: !root.busy
                inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
                onEditingFinished: root.ask()
                onAccepted: root.submit()
            }
        }
        FormField {
            Layout.fillWidth: true
            visible: !root.program
            label: qsTr("Key")
            TaosField {
                id: key
                objectName: "addKey"
                Layout.fillWidth: true
                implicitHeight: Look.minHit
                accessibleName: qsTr("Key")
                enabled: !root.busy
                echoMode: TextInput.Password
                passwordMaskDelay: 0
                Accessible.passwordEdit: true
                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                onAccepted: root.submit()
            }
        }
        FormField {
            Layout.fillWidth: true
            label: qsTr("Name")
            TaosField {
                id: name
                objectName: "addName"
                Layout.fillWidth: true
                implicitHeight: Look.minHit
                accessibleName: qsTr("Name")
                enabled: !root.busy
                onAccepted: root.submit()
            }
        }
        NoteCard {
            objectName: "probeAnswer"
            visible: root.answer !== ""
            tone: root.answer === "yes" ? "success" : "warning"
            glyph: root.answer === "yes" ? "check-circle" : "alert"
            title: root.answer !== "yes" ? qsTr("No answer from this address.")
                   : root.program ? qsTr("The program answers.") : qsTr("The service answers. The key is tried when you add it.")
        }
        NoteCard {
            objectName: "addError"
            visible: root.engine.actionError !== ""
            tone: "danger"
            glyph: "alert"
            title: root.engine.actionError
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            Item { Layout.fillWidth: true }
            PillButton { objectName: "addCancel"; big: true; text: qsTr("Cancel"); enabled: !root.busy; onClicked: root.dismiss() }
            PillButton {
                objectName: "addAccept"
                big: true
                variant: "primary"
                text: root.busy ? qsTr("Adding...") : qsTr("Add")
                enabled: !root.busy && name.text.trim() !== ""
                onClicked: root.submit()
            }
        }
    }
}
