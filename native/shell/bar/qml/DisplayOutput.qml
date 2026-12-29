// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One screen: what it runs at now, its scale, its refresh rate and the recommended settings.
Column {
    id: od
    required property int index
    readonly property var o: Display.outputs[od.index] || ({})
    spacing: 8

    MenuRow {
        id: screen
        title: od.o.label || ""
        subtitle: od.o.modeText || ""
        accessibleName: qsTr("%1, current: %2").arg(title).arg(subtitle)
        interactive: false
        emphasized: true
        ticked: false
        MonitorGlyph { anchors.centerIn: parent; color: screen.glyphColor }
    }

    SectionLabel { text: qsTr("Scale") }
    Choice {
        label: qsTr("Scale for %1").arg(od.o.label || "")
        namePrefix: "scale_"
        options: (od.o.scales || []).map(function (p) {
            return { value: String(p), label: qsTr("%1 %").arg(p), name: qsTr("%1 percent").arg(p) }
        })
        current: String(od.o.scalePercent)
        onPicked: function (v) { Display.setScale(od.o.name, Number(v) / 100) }
    }
    PanelNote {
        visible: Display.xwaylandPresent && Display.anyScaled
        text: qsTr("Older X11 apps are scaled up and can look soft.")
    }

    SectionLabel { visible: rates.visible; text: qsTr("Refresh rate") }
    Choice {
        id: rates
        visible: !!od.o.rates && od.o.rates.length > 0
        label: qsTr("Refresh rate for %1").arg(od.o.label || "")
        namePrefix: "rate_"
        options: (od.o.rates || []).map(function (r) { return { value: String(r.mHz), label: r.text } })
        current: { const a = (od.o.rates || []).filter(function (r) { return r.current }); return a.length ? String(a[0].mHz) : "" }
        onPicked: function (v) { Display.setRefresh(od.o.name, Number(v)) }
    }

    MenuRow {
        id: rec
        title: qsTr("Use recommended settings")
        subtitle: od.o.recommendedText || ""
        accessibleName: qsTr("Use recommended settings for %1").arg(od.o.label || "")
        emphasized: od.o.isRecommended === true
        onActivated: Display.useRecommended(od.o.name)
        MonitorGlyph { anchors.centerIn: parent; color: rec.glyphColor }
    }
}
