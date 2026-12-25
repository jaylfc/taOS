// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// The create/edit form for one routine: title, instructions, who, and what starts it.
// A dialog on a desktop, a bottom sheet on a phone. `engine` is the RoutinesEngine;
// `routine` is set when editing (then the trigger kind is locked) and null when creating.
C.Popup {
    id: root
    objectName: "routineForm"
    property RoutinesEngine engine   // RoutinesEngine, set by RoutinesTab
    property var routine: null  // null = create
    property bool sheet: false
    modal: true
    dim: true
    focus: true
    padding: 0
    width: sheet && parent ? parent.width : 520
    x: sheet ? 0 : (parent ? (parent.width - width) / 2 : 0)
    y: sheet && parent ? parent.height - height : (parent ? Math.max(Look.space5, (parent.height - height) / 3) : 0)
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: sheet ? Look.radiusAsk : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }
    onOpened: {
        formWho.currentIndex = whoIndex();
        triggerKind.currentIndex = triggerIndex();
        cronExprField.text = isEditing ? (routine.cronExpr || "") : "";
        scheduleWords();
        root.engine.clearCreateError();
        if (isEditing) root.engine.clearActionError();
        if (!isEditing) formTitle.forceActiveFocus();
    }

    readonly property bool isEditing: root.routine !== null
    readonly property string assigneeId: isEditing ? (root.routine.assigneeId || "") : ""
    readonly property string cronExpr: isEditing ? (root.routine.cronExpr || "") : ""

    // Nobody first, then the members the engine knows by name.
    readonly property var whoOptions: (function () {
        const list = [{id: "", name: qsTr("nobody")}];
        const names = root.engine ? root.engine.assigneeNames : {};
        for (const id in names) list.push({id: id, name: names[id]});
        return list;
    })()
    function whoIndex() {
        const opts = whoOptions;
        for (let i = 0; i < opts.length; ++i)
            if (opts[i].id === assigneeId) return i;
        return 0;
    }
    function triggerIndex() {
        const k = isEditing ? root.routine.triggerKind : "cron";
        if (k === "cron") return 0;
        if (k === "webhook") return 1;
        return 2;
    }

    property bool submitting: false
    property string presetPattern: ""
    property string scheduleWordsText: ""
    property bool isCustom: true

    Connections {
        target: engine
        function onCreateErrorChanged() {
            if (!engine || !submitting) return;
            if (engine.createError !== "") submitting = false; // refused: stay open
        }
        function onActionErrorChanged() {
            if (!engine || !submitting) return;
            if (engine.actionError !== "") submitting = false;
        }
        function onAssigneeNamesChanged() {
            if (!engine || !root.isEditing || !formWho) return;
            formWho.currentIndex = whoIndex();
        }
        function onRoutineCreated() {
            if (!engine || !submitting) return;
            submitting = false;
            root.close();
        }
        function onRoutineUpdated(updated) {
            if (!engine || !submitting) return;
            if (!root.isEditing || updated.id === root.routine.id) {
                submitting = false;
                root.close();
            }
        }
    }

    function scheduleWords() {
        const expr = cronExprField.text;
        presetPattern = expr;
        if (expr === "") { scheduleWordsText = ""; isCustom = true; return; }
        const d = CronWords.describe(expr);
        scheduleWordsText = d.text;
        isCustom = d.isCustom;
    }

    function submit() {
        const title = formTitle.text;
        const bodyText = formInstructions.text;
        const who = whoOptions[formWho.currentIndex].id;
        let kind = "cron";
        if (triggerKind.currentIndex === 1) kind = "webhook";
        else if (triggerKind.currentIndex === 2) kind = "api";
        const cron = cronExprField.text;
        if (root.isEditing) {
            const changes = {};
            if (title !== root.routine.title) changes["title"] = title;
            if (bodyText !== root.routine.bodyTemplate) changes["bodyTemplate"] = bodyText;
            if (who !== root.routine.assigneeId) changes["assigneeId"] = who;
            if (cron !== root.routine.cronExpr) changes["cronExpr"] = cron;
            let haveChange = false;
            for (const k of Object.keys(changes)) {
                if (changes[k] !== "") { haveChange = true; break; }
            }
            if (!haveChange) {
                root.engine.clearActionError();
                return;
            }
            root.submitting = true;
            root.engine.updateRoutine(root.routine.id, changes);
        } else {
            root.submitting = true;
            root.engine.createRoutine(title, bodyText, who, kind, cron);
        }
    }

    contentItem: ColumnLayout {
        id: column
        Layout.fillWidth: true
        spacing: Look.space3

        FormField {
            label: qsTr("Title")
            Layout.fillWidth: true
            control: TaosField {
                id: formTitle
                objectName: "formTitle"
                text: isEditing ? root.routine.title : ""
                placeholderText: qsTr("Title")
                accessibleName: qsTr("Title")
                Accessible.role: Accessible.EditableText
                font.pixelSize: Look.bodyMedium
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                onAccepted: formInstructions.forceActiveFocus()
            }
        }

        FormField {
            label: qsTr("Instructions")
            Layout.fillWidth: true
            control: TaosArea {
                id: formInstructions
                objectName: "formInstructions"
                text: isEditing ? root.routine.bodyTemplate : ""
                placeholderText: qsTr("What it does")
                accessibleName: qsTr("Instructions")
                Accessible.role: Accessible.EditableText
                Layout.fillWidth: true
                rows: 3
                maximumLength: 1000
            }
        }

        FormField {
            label: qsTr("Who")
            Layout.fillWidth: true
            control: TaosCombo {
                id: formWho
                objectName: "formWho"
                model: whoOptions
                textRole: "name"
                valueRole: "id"
                accessibleName: qsTr("Who the task is assigned to")
                Accessible.role: Accessible.ComboBox
                Layout.fillWidth: true
            }
        }

        RowLayout {
            spacing: Look.space2
            TaosText {
                text: qsTr("Starts with")
                font.pixelSize: Look.body
                color: Look.textSecondary
                Layout.alignment: Qt.AlignVCenter
            }
            TaosCombo {
                id: triggerKind
                objectName: "formTriggerKind"
                model: [qsTr("Schedule"), qsTr("Webhook"), qsTr("API / manual")]
                enabled: !root.isEditing
                accessibleName: qsTr("How the routine starts")
                Accessible.role: Accessible.ComboBox
                currentIndex: triggerIndex()
                Layout.fillWidth: true
            }
        }
        TaosText {
            visible: root.isEditing
            text: qsTr("The trigger kind is set when a routine is created and cannot be changed.")
            font.pixelSize: Look.small
            color: Look.textSecondary
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
        }

        C.GroupBox {
            id: scheduleBox
            objectName: "scheduleBox"
            title: qsTr("Schedule")
            visible: triggerKind.currentIndex === 0
            Layout.fillWidth: true
            ColumnLayout {
                spacing: Look.space2
                anchors.fill: parent
                anchors.margins: Look.space2
                Layout.fillWidth: true

                RowLayout {
                    spacing: Look.space2
                    TaosButton {
                        id: presetEveryHour
                        objectName: "presetEveryHour"
                        text: qsTr("Every hour")
                        variant: presetPattern === "0 * * * *" ? "primary" : "default"
                        glyph: "clock"
                        accessibleName: qsTr("Every hour")
                        Accessible.role: Accessible.Button
                        height: sheet ? Look.minHit : 34
                        Layout.fillWidth: true
                        onClicked: { cronExprField.text = "0 * * * *"; root.engine.clearCreateError(); }
                    }
                    TaosButton {
                        id: presetEveryDayAtThree
                        objectName: "presetEveryDayAtThree"
                        text: qsTr("Every day at 3")
                        variant: presetPattern === "0 3 * * *" ? "primary" : "default"
                        glyph: "clock"
                        accessibleName: qsTr("Every day at 3")
                        Accessible.role: Accessible.Button
                        height: sheet ? Look.minHit : 34
                        Layout.fillWidth: true
                        onClicked: { cronExprField.text = "0 3 * * *"; root.engine.clearCreateError(); }
                    }
                    TaosButton {
                        id: presetEveryFifteenMin
                        objectName: "presetEveryFifteenMin"
                        text: qsTr("Every 15 minutes")
                        variant: presetPattern === "*/15 * * * *" ? "primary" : "default"
                        glyph: "clock"
                        accessibleName: qsTr("Every 15 minutes")
                        Accessible.role: Accessible.Button
                        height: sheet ? Look.minHit : 34
                        Layout.fillWidth: true
                        onClicked: { cronExprField.text = "*/15 * * * *"; root.engine.clearCreateError(); }
                    }
                    TaosButton {
                        id: presetEveryWeekAtTime
                        objectName: "presetEveryWeekAtTime"
                        text: qsTr("Every week on a day at a time")
                        variant: presetPattern === "0 9 * * 1" ? "primary" : "default"
                        glyph: "clock"
                        accessibleName: qsTr("Every week on a day at a time")
                        Accessible.role: Accessible.Button
                        height: sheet ? Look.minHit : 34
                        Layout.fillWidth: true
                        onClicked: { cronExprField.text = "0 9 * * 1"; root.engine.clearCreateError(); }
                    }
                    Item { Layout.fillWidth: true }
                }

                FormField {
                    label: qsTr("Cron expression")
                    Layout.fillWidth: true
                    error: root.engine ? (root.isEditing ? root.engine.actionError : root.engine.createError) : ""
                    errorName: "cronError"
                    control: TaosField {
                        id: cronExprField
                        objectName: "cronExprField"
                        text: cronExpr
                        placeholderText: qsTr("0 * * * *")
                        accessibleName: qsTr("Cron expression")
                        Accessible.role: Accessible.EditableText
                        onTextChanged: {
                            root.engine.clearCreateError();
                            if (root.isEditing) root.engine.clearActionError();
                            scheduleWords();
                        }
                        Layout.fillWidth: true
                    }
                }

                TaosText {
                    objectName: "formWords"
                    visible: cronExprField.text !== ""
                    text: scheduleWordsText + (scheduleWordsText !== "" ? " (UTC)" : "")
                    font.pixelSize: Look.body
                    color: isCustom ? Look.textSecondary : Look.text
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                }
            }
        }

        RowLayout {
            spacing: Look.space2
            Item { Layout.fillWidth: true }
            TaosButton {
                id: formCancel
                objectName: "formCancel"
                text: qsTr("Cancel")
                variant: "ghost"
                accessibleName: qsTr("Cancel")
                Accessible.role: Accessible.Button
                height: sheet ? Look.minHit : 34
                onClicked: root.close()
            }
            TaosButton {
                id: formAction
                objectName: "formAction"
                text: root.isEditing ? qsTr("Update") : qsTr("Create")
                variant: "primary"
                accessibleName: root.isEditing ? qsTr("Update routine") : qsTr("Create routine")
                Accessible.role: Accessible.Button
                enabled: !root.submitting
                height: sheet ? Look.minHit : 34
                onClicked: root.submit()
            }
        }
    }
}
