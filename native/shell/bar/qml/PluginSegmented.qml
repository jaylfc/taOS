// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's one-of-a-few choice. `options` is a state key (a list the engine reports) or a fixed list;
// `labels` gives each value its short label and its full spoken name.
MenuSegmented {
    id: s
    property var face: null
    property var spec: ({})
    readonly property var values: !face || face.revision < 0 ? []
                                  : typeof spec.options === "string" ? face.list(spec.options)
                                  : (spec.options || []).map(function (o) { return typeof o === "string" ? o : o.value })
    function labelOf(v) {
        const l = spec.labels ? spec.labels[v] : undefined
        if (l && l.label) return l
        const fixed = typeof spec.options === "object" ? (spec.options || []).filter(function (o) { return o.value === v }) : []
        return fixed.length ? fixed[0] : { label: v, name: v }
    }
    objectName: "plugin_segmented"
    height: 40
    label: spec.label || ""
    namePrefix: (spec.current || "seg") + "_"
    options: values.map(function (v) { const l = labelOf(v); return { value: v, label: l.label, name: l.name || l.label } })
    current: face && face.revision >= 0 ? face.str(spec.current) : ""
    pending: face && face.revision >= 0 && spec.pending ? face.str(spec.pending) : ""
    onPicked: function (v) { if (v !== current && v !== pending) face.invoke(spec.action, v) }
}
