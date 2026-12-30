// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// "Look": place, size, magnification, how sections are drawn, edge, screens, hiding, and which apps the apps section
// shows. Every choice applies at once; the sliders write on release (DockSliderRow).
Column {
    id: look
    spacing: 9
    readonly property int labelWidth: 112

    component Row_: Item {
        id: r
        property string label
        default property alias content: slot.data
        width: look.width
        height: 36
        Text {
            anchors.verticalCenter: parent.verticalCenter
            width: look.labelWidth - 6
            elide: Text.ElideRight
            text: r.label
            color: Theme.textSecondary
            font.family: Theme.fontStack
            font.pixelSize: 14
        }
        Item { id: slot; x: look.labelWidth; width: parent.width - x; height: parent.height }
    }
    component Pick: Row_ {
        id: p
        property string name
        property string key
        property var options
        DockSegments {
            objectName: "dock-look-" + p.name
            width: parent.width
            label: p.label
            options: p.options
            current: String(DockSettings[p.key])
            onPicked: (v) => Dock.setSetting(p.key, v)
        }
    }

    Text { text: qsTr("Look"); color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: 13; font.weight: Font.DemiBold }
    Pick {
        label: qsTr("Place"); name: "position"; key: "position"
        options: [{value: "bottom", text: qsTr("Bottom")}, {value: "left", text: qsTr("Left")}, {value: "right", text: qsTr("Right")}]
    }
    DockSliderRow {
        objectName: "dock-settings-size"
        labelWidth: look.labelWidth
        label: qsTr("Size"); key: "size"; from: 20; to: 64; chosen: DockSettings.sizePx
        lowText: qsTr("Small"); highText: qsTr("Large"); spoken: qsTr("%1 pixels").arg(chosen)
    }
    DockSliderRow {
        objectName: "dock-settings-magnify"
        labelWidth: look.labelWidth
        label: qsTr("Magnification"); key: "magnify"; chosen: DockSettings.magnifyLevel
        lowText: qsTr("Off"); highText: qsTr("Large"); spoken: chosen === 0 ? qsTr("Off") : qsTr("%1 percent").arg(chosen)
    }
    Pick {
        label: qsTr("Sections"); name: "style"; key: "zoneStyle"
        options: [{value: "theme", text: qsTr("Theme")}, {value: "pills", text: qsTr("Islands")}, {value: "dividers", text: qsTr("Lines")}, {value: "gaps", text: qsTr("Gaps")}]
    }
    Pick {
        label: qsTr("AI limits"); name: "limits"; key: "limitsStyle"
        options: [{value: "rings", text: qsTr("Rings")}, {value: "numbers", text: qsTr("Numbers")}, {value: "names", text: qsTr("Names")}]
    }
    Pick {
        label: qsTr("Edge"); name: "edge"; key: "attached"
        options: [{value: "false", text: qsTr("Floating")}, {value: "true", text: qsTr("Attached")}]
    }
    Pick {
        label: qsTr("Screens"); name: "screens"; key: "outputs"
        options: [{value: "primary", text: qsTr("Main")}, {value: "all", text: qsTr("All")}]
    }
    Row_ {
        label: qsTr("Hide")
        DockSegments {
            objectName: "dock-look-hide"
            width: parent.width
            label: qsTr("Hide")
            options: [{value: "never", text: qsTr("Never")}, {value: "tiling", text: qsTr("When tiling")}, {value: "always", text: qsTr("Always")}]
            current: DockSettings.autohide ? "always" : DockSettings.hideInTiling ? "tiling" : "never"
            onPicked: (v) => {
                Dock.setSetting("autohide", v === "always" ? "true" : "false")
                if (v !== "always") Dock.setSetting("hideInTiling", v === "tiling" ? "true" : "false")
            }
        }
    }
    Pick {
        label: qsTr("Minimise windows into app icon"); name: "minimise"; key: "minimiseIntoIcon"
        options: [{value: "false", text: qsTr("Off")}, {value: "true", text: qsTr("On")}]
    }
    Text {
        width: parent.width
        wrapMode: Text.WordWrap
        text: qsTr("Minimised windows share their app's icon instead of a separate item.")
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: 12
    }
    Row_ {
        label: qsTr("Apps shown")
        DockSegments {
            objectName: "dock-look-apps"
            width: parent.width
            label: qsTr("Apps shown")
            switches: true
            options: [{value: "pinned", text: qsTr("Pinned"), on: DockSettings.zonesShown.pinned === true},
                      {value: "open", text: qsTr("Open"), on: DockSettings.zonesShown.open === true}]
            onPicked: (v) => DockSettings.setZoneShown(v, DockSettings.zonesShown[v] !== true)
        }
    }
}
