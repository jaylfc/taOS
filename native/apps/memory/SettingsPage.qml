// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The memory model, the service and the settings the service describes itself.
PageFrame {
    id: root
    objectName: "settingsPage"
    signal modelAsked()
    signal serviceAsked()

    readonly property var m: engine ? engine.modelView : ({})
    readonly property var s: engine ? engine.service : ({})
    readonly property var f: engine ? engine.form : ({ fields: [] })
    readonly property bool mayChange: engine !== undefined && engine.admin
    readonly property bool idle: engine !== undefined && engine.busy === ""

    title: qsTr("Settings")
    detail: qsTr("How the memory service works for everyone on this controller.")
    glyph: "sliders"
    discColor: Look.fillHue("grey")
    actions: RoundButton {
        objectName: "reload"
        glyph: "refresh"
        accessibleName: qsTr("Reload settings")
        onClicked: {
            root.engine.discardEdits()
            root.engine.refresh()
        }
    }

    NoteCard {
        objectName: "readOnly"
        visible: !root.mayChange
        glyph: "lock"
        title: qsTr("Only an administrator can see and change the service")
    }

    SectionTitle { text: qsTr("Memory model") }
    CardGroup {
        CardRow {
            first: true
            glyph: "cpu"
            title: root.m.known ? (root.m.supported ? root.m.name : qsTr("Not available"))
                                : root.m.error ? qsTr("Not known") : qsTr("Looking...")
            detail: root.m.known && !root.m.supported ? qsTr("Choosing a memory model needs a newer memory service.")
                    : root.m.error || qsTr("Used to title and sum up sessions.")
            PillButton {
                objectName: "changeModel"
                visible: root.mayChange && root.m.supported === true
                enabled: root.idle
                big: true
                text: qsTr("Change")
                accessibleName: qsTr("Change the memory model")
                onClicked: root.modelAsked()
            }
        }
        CardRow {
            visible: root.mayChange && root.m.supported === true && root.m.builtIn === false
            title: qsTr("Built-in default")
            detail: qsTr("Let the memory service choose.")
            PillButton {
                objectName: "useBuiltIn"
                enabled: root.idle
                big: true
                text: qsTr("Use it")
                accessibleName: qsTr("Use the built-in default model")
                onClicked: root.engine.useBuiltInModel()
            }
        }
    }

    SectionTitle { visible: root.mayChange; text: qsTr("Memory service") }
    CardGroup {
        visible: root.mayChange
        CardRow {
            objectName: "serviceRow"
            first: true
            glyph: root.s.known && !root.s.reachable ? "wifi-off" : "server"
            title: root.s.known ? root.s.where : root.s.error ? qsTr("Not known") : qsTr("Looking...")
            detail: !root.s.known ? root.s.error || ""
                    : [root.s.reachable ? qsTr("Answering") : qsTr("Not answering"), root.s.backend,
                       root.s.tier ? qsTr("tier %1").arg(root.s.tier) : ""].filter(x => !!x).join(" · ")
            PillButton {
                objectName: "changeService"
                visible: root.s.known === true
                enabled: root.idle
                big: true
                text: qsTr("Change")
                accessibleName: qsTr("Use a memory service on another computer")
                onClicked: root.serviceAsked()
            }
        }
        CardRow {
            visible: root.s.known === true && !root.s.local
            title: qsTr("This controller's own")
            detail: qsTr("Go back to the memory service that runs here.")
            PillButton {
                objectName: "useLocal"
                enabled: root.idle
                big: true
                text: qsTr("Use it")
                accessibleName: qsTr("Use this controller's memory service")
                onClicked: root.engine.useLocalService()
            }
        }
    }

    SectionTitle { visible: root.mayChange; text: qsTr("Behaviour") }
    NoteCard {
        objectName: "settingsError"
        visible: root.mayChange && !!root.f.error
        tone: "danger"
        glyph: "wifi-off"
        title: root.f.loaded ? qsTr("These may be old") : qsTr("The settings could not be read")
        detail: root.f.error || ""
        buttonText: qsTr("Try again")
        onPressed: root.engine.refresh()
    }
    Repeater {
        model: root.mayChange && root.f.loading && !root.f.loaded ? 4 : 0
        Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 56; radius: Look.radiusRow }
    }
    EmptyState {
        Layout.fillWidth: true
        visible: root.mayChange && root.f.loaded === true && root.f.fields.length === 0
        glyph: "sliders"
        title: qsTr("No settings available")
    }
    CardGroup {
        visible: root.mayChange && (root.f.fields || []).length > 0
        Repeater {
            // by count, so a field keeps its item, and its focus, while it is typed in
            model: (root.f.fields || []).length
            SettingField {
                required property int index
                engine: root.engine
                field: (root.f.fields || [])[index] || ({})
                first: index === 0
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: root.mayChange && root.f.loaded === true
        spacing: Look.space2
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "discard"
            visible: root.f.dirty === true
            big: true
            text: qsTr("Undo changes")
            onClicked: root.engine.discardEdits()
        }
        PillButton {
            objectName: "save"
            big: true
            variant: "primary"
            enabled: root.f.canSave === true
            text: root.engine && root.engine.busy === "settings" ? qsTr("Saving...") : qsTr("Save")
            accessibleName: qsTr("Save settings")
            onClicked: root.engine.saveSettings()
        }
    }
}
