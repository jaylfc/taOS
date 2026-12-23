// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// Where one app, engine, model or app in an app group runs: any card (the default) or the cards chosen, a memory limit under
// Advanced, and the sentence that says what the choice does. Apply asks first (GpuConfirm) and never restarts.
Column {
    id: ed
    property var gpu: Settings.gpu
    readonly property var subj: gpu.subject
    readonly property var cards: gpu.cards
    readonly property bool hasCards: gpu.probeAvailable && cards.length > 0
    // an app in an app group may not be able to take a card (no CUDA grant, or this computer cannot hand one over)
    readonly property bool cardsChoosable: subj.cardsChoosable !== false
    readonly property var unavailable: subj.unavailableCards || []
    property bool compact: false
    property bool advancedOpen: false
    // the page asks first: action "apply" or "reset", with the sentence for what it does
    signal confirmRequested(string action, string effect)

    // the draft: what the controls show until Apply
    property bool draftAny: true
    property var draftGpus: []
    property bool limitOn: false
    property string ramGb: ""
    property string localError: ""
    // The field shows GB with one decimal, the limit itself is in MiB: 12345 MiB is shown as 12.1.
    function gbText(mib) { return String(Math.round(mib / 1024 * 10) / 10) }
    function load() {
        draftAny = subj.anyCard !== false
        draftGpus = (subj.gpus || []).slice()
        limitOn = (subj.ramLimitMib || -1) > 0
        ramGb = limitOn ? gbText(subj.ramLimitMib) : ""
        localError = ""
    }
    onSubjChanged: load()
    Component.onCompleted: load()

    readonly property int ramMib: {
        if (!limitOn || !subj.ramCapApplies) return -1
        // still the limit that holds, or the default, as shown: that exact one, not the rounded number
        const shown = [subj.ramLimitMib, subj.ramDefaultMib].find(m => m > 0 && gbText(m) === ramGb.trim())
        if (shown !== undefined) return shown
        const v = Number(ramGb.trim())
        return isFinite(v) && v > 0 ? Math.round(v * 1024) : 0   // 0: not a valid number yet
    }
    readonly property bool dirty: draftAny !== (subj.anyCard !== false)
        || (!draftAny && JSON.stringify(draftGpus.slice().sort()) !== JSON.stringify((subj.gpus || []).slice().sort()))
        || (subj.ramCapApplies === true && ramMib !== (subj.ramLimitMib || -1))
    readonly property string effectText: gpu.effect(draftAny, draftGpus, ramMib > 0 ? ramMib : -1)

    function chosen(uuid) { return draftGpus.indexOf(uuid) >= 0 }
    function flip(uuid) {
        const next = draftGpus.filter(g => g !== uuid)
        if (next.length === draftGpus.length) next.push(uuid)
        draftGpus = next
    }
    function requestApply() {
        if (limitOn && subj.ramCapApplies && ramMib <= 0) {
            localError = qsTr("Enter the memory limit in GB, for example 8, or switch the limit off.")
            return
        }
        if (!draftAny && draftGpus.length === 0) {
            localError = qsTr("Choose at least one card, or pick Any card.")
            return
        }
        localError = ""
        confirmRequested("apply", effectText)
    }
    function commit(action) {
        if (action === "reset") gpu.resetToDefault()
        else gpu.apply(draftAny, draftGpus, ramMib > 0 ? ramMib : -1)
    }

    width: parent ? parent.width : 400
    spacing: 24

    Group {
        SRow {
            settingId: "gpu.runsOn"
            unavailable: !ed.hasCards || !ed.cardsChoosable
            note: !ed.cardsChoosable ? (ed.subj.cardsNote || "")
                : !ed.gpu.probeAvailable ? qsTr("taOS could not read the cards just now.")
                : ed.cards.length === 0 ? qsTr("There is no graphics card to choose.") : ""
            Segmented {
                objectName: "gpuMode"
                label: qsTr("Runs on")
                fill: ed.compact
                width: ed.compact ? 220 : implicitWidth
                options: [{ value: "any", label: qsTr("Any card") }, { value: "pick", label: qsTr("Choose cards") }]
                current: ed.draftAny ? "any" : "pick"
                onPicked: (v) => {
                    ed.draftAny = v === "any"
                    const open = ed.cards.filter(c => ed.unavailable.indexOf(c.uuid) < 0)
                    if (!ed.draftAny && ed.draftGpus.length === 0 && open.length === 1) ed.draftGpus = [open[0].uuid]
                }
            }
        }
        Item {
            visible: !ed.draftAny && ed.hasCards && ed.cardsChoosable
            width: parent.width
            implicitHeight: tiles.implicitHeight + 32
            Flow {
                id: tiles
                x: 16; y: 16
                width: parent.width - 32
                spacing: 12
                Repeater {
                    model: ed.cards
                    delegate: GpuCardTile {
                        required property var modelData
                        width: ed.compact ? tiles.width : (tiles.width - 12) / 2
                        card: modelData
                        selectable: true
                        chosen: ed.chosen(modelData.uuid)
                        unavailableText: ed.unavailable.indexOf(modelData.uuid) >= 0 ? qsTr("Not available to apps on this computer") : ""
                        onFlipped: ed.flip(modelData.uuid)
                    }
                }
            }
        }
    }

    // the effect, in plain words, before anything is applied
    Rectangle {
        width: parent.width
        height: effectRow.implicitHeight + 28
        radius: 10
        color: TaosStyle.raised
        border.width: 1
        border.color: TaosStyle.hairline
        RowLayout {
            id: effectRow
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 14 }
            spacing: 10
            Icon { name: "about"; size: 18; color: TaosStyle.accent; Layout.alignment: Qt.AlignTop }
            Txt {
                objectName: "gpuEffect"
                Layout.fillWidth: true
                text: ed.effectText
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
    }

    Group {
        SRow {
            title: qsTr("Advanced")
            description: qsTr("Memory limit, graphics memory budget, combining cards.")
            Btn {
                objectName: "gpuAdvanced"
                function toggle() { ed.advancedOpen = !ed.advancedOpen }
                text: ed.advancedOpen ? qsTr("Hide") : qsTr("Show")
                Accessible.name: ed.advancedOpen ? qsTr("Hide advanced settings") : qsTr("Show advanced settings")
                onClicked: toggle()
            }
        }
    }
    Group {
        visible: ed.advancedOpen
        footnote: ed.subj.ramDefaultMib > 0
            ? qsTr("%1 GB is the default. Switch the limit off to let the app group use all the memory the computer has.").arg(ed.gbText(ed.subj.ramDefaultMib))
            : qsTr("None is the default: no limit beyond what the computer has.")
        SRow {
            settingId: "gpu.memory"
            unavailable: !ed.subj.ramCapApplies
            note: ed.subj.ramCapApplies ? (ed.subj.kind === "groupapp" ? qsTr("Applies to the whole app group: it holds the largest limit any of its apps asks for.") : "")
                : ed.subj.kind === "groupapp" ? (ed.subj.cardsNote || "")
                : qsTr("Coming later for engines and apps: only models and apps in app groups can be limited today.")
            Toggle {
                label: qsTr("Limit memory")
                checked: ed.limitOn
                onFlipped: (on) => {
                    ed.limitOn = on
                    ed.localError = ""
                    if (on && ed.ramGb === "" && ed.subj.ramDefaultMib > 0) ed.ramGb = ed.gbText(ed.subj.ramDefaultMib)
                }
            }
            GpuField {
                visible: ed.limitOn
                text: ed.ramGb
                placeholderText: qsTr("GB")
                label: qsTr("Memory limit in GB")
                onEdited: (t) => { ed.ramGb = t; ed.localError = "" }
            }
        }
        SRow {
            title: qsTr("Graphics memory budget")
            note: qsTr("Coming later: reserve part of a card's memory for this.")
            unavailable: true
            GpuField { objectName: "vramBudget"; enabled: false; placeholderText: qsTr("None"); label: qsTr("Graphics memory budget") }
        }
        SRow {
            title: qsTr("Combine memory")
            note: qsTr("Coming later: let one model spread across the chosen cards as if they were one.")
            unavailable: true
            Toggle { objectName: "combineMemory"; enabled: false; label: qsTr("Combine memory") }
        }
    }

    Txt {
        width: parent.width
        visible: text.length > 0
        text: ed.localError.length ? ed.localError : (ed.gpu.applyError.length ? ed.gpu.applyError : ed.gpu.applyNotice)
        color: ed.localError.length || ed.gpu.applyError.length ? TaosStyle.danger : TaosStyle.ok
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    Flow {
        width: parent.width
        spacing: 8
        Btn {
            objectName: "gpuApply"
            kind: "accent"
            text: ed.gpu.busy ? qsTr("Applying...") : qsTr("Apply...")
            enabled: ed.dirty && !ed.gpu.busy
            onClicked: ed.requestApply()
        }
        Btn {
            text: qsTr("Reset to any card")
            enabled: !ed.gpu.busy && (ed.subj.anyCard === false || ed.subj.ramIsSet === true)
            onClicked: ed.confirmRequested("reset", ed.gpu.resetEffect())
        }
    }
}
