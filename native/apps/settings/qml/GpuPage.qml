// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

// Settings > Graphics cards & memory: the cards taOS can use, with live memory use, and for each app, engine, model
// or app in an app group which cards it may use and how much memory it may take. A face over Settings.gpu (src/gpupage.*);
// the same settings are reachable through the controller API and taos-appgroups.
PageFrame {
    id: page
    sectionId: "gpu"
    title: qsTr("Graphics cards & memory")   // the sidebar says "Graphics & memory"
    readonly property var gpu: Settings.gpu
    readonly property bool editing: gpu.subject.id !== undefined
    readonly property bool compact: contentWidth < 520
    phase: gpu.phase === "ready" ? "ready" : gpu.phase
    message: gpu.message
    onRetry: gpu.refresh()
    Binding { target: page.gpu; property: "active"; value: page.visible }

    // ---- the list: cards, then everything that can be placed ----------------------------------------------------
    BodyText {
        visible: !page.editing
        width: parent.width
        text: qsTr("Choose which graphics cards each app, engine and model may use, and how much memory it may take. Everything can use any card until you choose.")
        color: Look.textSecondary
    }
    SettingGroup {
        visible: !page.editing
        heading: qsTr("Graphics cards")
        settingId: "gpu.cards"
        Item {
          width: parent.width
          implicitHeight: cardColumn.implicitHeight + 28
          Column {
            id: cardColumn
            x: 18; y: 14
            width: parent.width - 36
            Flow {
                id: cardFlow
                width: parent.width
                spacing: 12
                visible: page.gpu.cards.length > 0
                Repeater {
                    model: page.gpu.cards
                    delegate: GpuCardTile {
                        required property var modelData
                        width: page.compact ? cardFlow.width : (cardFlow.width - 12) / 2
                        card: modelData
                    }
                }
            }
            BodyText {
                visible: page.gpu.cards.length === 0
                width: parent.width
                objectName: "gpuNoCards"
                text: page.gpu.probeAvailable
                      ? qsTr("No graphics card found. Apps, engines and models run on the processor.")
                      : qsTr("taOS could not read the graphics cards just now. Settings you made are kept; try again in a moment.")
                color: page.gpu.probeAvailable ? Look.textSecondary : Look.warning
            }
          }
        }
    }
    SettingGroup {
        visible: !page.editing
        heading: page.gpu.groupFilterName.length ? qsTr("Apps in %1").arg(page.gpu.groupFilterName) : qsTr("Apps, engines and models")
        footnote: qsTr("Apps in app groups run on this computer. Engines and models run on whichever device in your cluster hosts them.")
        Repeater {
            model: page.gpu.subjects
            delegate: GpuSubjectRow {
                required property var modelData
                item: modelData
                onClicked: page.gpu.select(modelData.kind, modelData.id, modelData.name)
            }
        }
        Item {
            visible: page.gpu.subjects.length === 0
            width: parent.width
            implicitHeight: emptyText.implicitHeight + 32
            BodyText {
                id: emptyText
                x: 18; y: 16
                width: parent.width - 36
                text: page.gpu.groupFilterName.length ? qsTr("No apps are installed in this group yet.")
                      : qsTr("Nothing to set yet. Apps, engines and models show here once taOS has used them or you have set one.")
                color: Look.textSecondary
            }
        }
    }

    PillButton { big: true;
        x: 4
        visible: !page.editing && page.gpu.groupFilterName.length > 0
        objectName: "gpuShowAll"
        text: qsTr("Show everything")
        Accessible.name: qsTr("Show every app, engine and model")
        onClicked: page.gpu.clearGroupFilter()
    }

    // ---- one subject --------------------------------------------------------------------------------------------
    PillButton {
        big: true
        visible: page.editing
        glyph: "chevron-left"
        text: qsTr("All items")
        accessibleName: qsTr("Back to all apps, engines and models")
        onClicked: page.gpu.closeSubject()
    }
    ColumnLayout {
        visible: page.editing
        width: parent.width
        spacing: 2
        BodyText {
            Layout.fillWidth: true
            objectName: "gpuSubjectName"
            text: page.gpu.subject.name || ""
            font.pixelSize: Look.title
            font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
        }
        BodyText { Layout.fillWidth: true; text: page.gpu.subject.kindLabel || ""; color: Look.textSecondary }
    }
    GpuSubjectEditor {
        id: editor
        objectName: "gpuEditor"
        visible: page.editing
        compact: page.compact
        onConfirmRequested: (action, effect) => {
            confirm.action = action
            confirm.effect = effect
            confirm.note = page.gpu.restartNote()
            confirm.open()
        }
    }

    GpuConfirm {
        id: confirm
        property string action: "apply"
        parent: page
        anchors.fill: parent
        z: 10
        onConfirmed: editor.commit(action)
    }
}
