// SPDX-License-Identifier: AGPL-3.0-or-later
// The meter lines, one per part the controller reports. A part that is not reported has no line.
import QtQuick
import Taos.Apps 1.0
import Taos.Activity 1.0
import "Words.js" as Words

Column {
    id: root
    property var eng: null           // the controller's own figures and their past
    property var meterData: null     // or those of another machine: Devices.convert(), nothing past
    readonly property var source: meterData || eng
    readonly property var gpus: source.gpus
    readonly property var history: source.history
    property string machine: ""
    property bool card: false
    readonly property var act: source.activity || ({})
    readonly property var cpu: act.cpu || ({})
    readonly property var cores: cpu.cores || []
    readonly property var mem: act.memory || ({})
    readonly property var npu: act.npu || ({})
    readonly property var npuCores: npu.cores || []
    readonly property var disk: act.disk || ({})
    readonly property var io: disk.io_rate || null
    readonly property var net: act.network || []
    readonly property var zram: act.zram || []
    readonly property var zones: act.thermal || []
    readonly property var temps: Words.temperatures(zones, root.gpus.length)
    spacing: card ? Look.space3 : 0

    function ghz() {
        var max = 0
        for (var i = 0; i < cores.length; ++i) max = Math.max(max, cores[i].freq_khz || 0)
        return max > 0 ? qsTr("%1 GHz").arg((max / 1000000).toFixed(1)) : ""
    }
    function processorName() {
        var hw = root.source.hardware || ({})
        var parts = [hw.board || "", Fmt.hardwareLabel("cpu", hw), hw.cpu && hw.cpu.arch ? hw.cpu.arch : ""]
        return Words.join(parts.filter(function (p, i) {
            return p && p !== "CPU" && parts.findIndex(function (q) { return q.toLowerCase() === p.toLowerCase() }) === i
        }))
    }

    MeterLine {
        baseObjectName: "meter_cpu"
        width: root.width; card: root.card; machine: root.machine
        visible: root.machine !== "" ? ("cpu" in root.act) : (root.cores.length > 0 || root.cpu.overall_percent !== undefined)
        title: qsTr("Processor")
        detail: Words.join([root.card && root.cores.length ? qsTr("%1 cores").arg(root.cores.length) : root.ghz(),
                            root.temps.cpu === null ? "" : Words.temperature(root.temps.cpu)])
        note: Words.join([root.card ? root.ghz() : "", root.processorName(),
                          root.cpu.load_avg ? qsTr("load %1").arg(root.cpu.load_avg.map(function (v) { return v.toFixed(2) }).join(" ")) : ""])
        value: (root.cpu.overall_percent === undefined || root.cpu.overall_percent === null) ? "" : Words.percent(root.cpu.overall_percent)
        sub: root.cores.length > 1 ? qsTr("all %1 cores").arg(root.cores.length) : ""
        cores: root.cores
        values: root.history.cpu || []
    }
    MeterLine {
        baseObjectName: "meter_memory"
        width: root.width; card: root.card; machine: root.machine
        visible: root.machine !== "" ? ("memory" in root.act) : root.mem.total_mb > 0
        title: qsTr("Memory")
        detail: root.mem.total_mb > 0 ? qsTr("%1 of %2 GB").arg(Words.gb(root.mem.used_mb)).arg(Words.gb(root.mem.total_mb)) : ""
        note: {
            var parts = []
            if (root.mem.swap_total_mb > 0)
                parts.push(qsTr("Swap %1 of %2, %3").arg(Fmt.mb(root.mem.swap_used_mb)).arg(Fmt.mb(root.mem.swap_total_mb))
                           .arg(Words.percent(root.mem.swap_percent || 0)))
            for (var i = 0; i < root.zram.length; ++i) {
                var z = root.zram[i]
                parts.push(qsTr("%1: %2 holds %3 (%4×)").arg(z.device).arg(Fmt.mb(z.compr_mb)).arg(Fmt.mb(z.orig_mb)).arg(Number(z.ratio).toFixed(1)))
            }
            return Words.join(parts)
        }
        value: (root.mem.percent === undefined || root.mem.percent === null) ? "" : Words.percent(root.mem.percent)
        sub: root.mem.swap_used_mb > 0 ? qsTr("%1 swapped").arg(Fmt.mb(root.mem.swap_used_mb)) : ""
        values: root.history.mem || []
    }
    Repeater {
        model: root.gpus.length
        GpuLine {
            required property int index
            width: root.width; card: root.card; machine: root.machine
            history: root.history; gpu: root.gpus[index]; total: root.gpus.length
            temp: root.temps.gpu
        }
    }
    MeterLine {
        baseObjectName: "meter_gpu_none"
        width: root.width; card: root.card; machine: root.machine
        visible: root.machine !== "" && ("gpus" in root.act) && (root.act.gpus === null || root.act.gpus === undefined)
        title: qsTr("Graphics card")
    }
    MeterLine {
        baseObjectName: "meter_npu"
        width: root.width; card: root.card; machine: root.machine
        visible: !!root.npu.type && root.npu.type !== "none"
        title: qsTr("NPU")
        detail: visible ? Words.join([root.npu.type, root.npu.tops ? qsTr("%1 TOPS").arg(root.npu.tops) : "",
                                      root.temps.npu === null ? "" : Words.temperature(root.temps.npu)]) : ""
        note: root.npu.freq_hz ? qsTr("%1 GHz").arg((root.npu.freq_hz / 1e9).toFixed(2)) : ""
        message: root.npuCores.length ? "" : qsTr("Per-core readings need debugfs access on the controller.")
        readonly property var knownNpuLoads: (root.npuCores && root.npuCores.length) ? root.npuCores.map(function (c) { return c.load_percent }).filter(function (v) { return v !== null && v !== undefined }) : []
        readonly property var samples: (machine !== "" && knownNpuLoads.length > 0)
            ? [knownNpuLoads.reduce(function (a, b) { return a + b }, 0) / knownNpuLoads.length]
            : ((root.history && root.history.npu !== undefined && root.history.npu !== null) ? root.history.npu : [])
        value: (root.npuCores && root.npuCores.length && samples && samples.length) ? Words.percent(samples[samples.length - 1]) : ""
        sub: root.npuCores.length > 1 ? qsTr("average of %1 cores").arg(root.npuCores.length) : ""
        cores: root.npuCores
        values: samples
    }
    MeterLine {
        baseObjectName: "meter_network"
        width: root.width; card: root.card; machine: root.machine
        visible: root.machine !== "" ? (("network" in root.act) && (root.act.network === null || root.act.network === undefined || root.net.length > 0)) : root.net.length > 0
        title: qsTr("Network")
        note: root.net.length ? root.net.map(function (n) {
            var rx = (n.rx_bps === null || n.rx_bps === undefined) ? qsTr("not known") : Fmt.netRate(n.rx_bps)
            var tx = (n.tx_bps === null || n.tx_bps === undefined) ? qsTr("not known") : Fmt.netRate(n.tx_bps)
            return qsTr("%1: %2 in, %3 out").arg(n.name).arg(rx).arg(tx)
        }).join("; ") : ""
        readonly property var rx: root.history.netRx || []
        readonly property var tx: root.history.netTx || []
        readonly property real rxNow: {
            var sum = 0
            var any = false
            for (var i = 0; i < root.net.length; ++i) {
                var v = root.net[i].rx_bps
                if (v === null || v === undefined) continue
                sum += v; any = true
            }
            return any ? sum : -1
        }
        readonly property real txNow: {
            var sum = 0
            var any = false
            for (var i = 0; i < root.net.length; ++i) {
                var v = root.net[i].tx_bps
                if (v === null || v === undefined) continue
                sum += v; any = true
            }
            return any ? sum : -1
        }
        value: visible && rx.length ? Fmt.netRate(rx[rx.length - 1])
            : (visible && rxNow >= 0 ? Fmt.netRate(rxNow) : "")
        sub: visible && tx.length ? qsTr("%1 out").arg(Fmt.netRate(tx[tx.length - 1]))
            : (visible && txNow >= 0 ? qsTr("%1 out").arg(Fmt.netRate(txNow)) : "")
        words: (rx.length || tx.length) ? [qsTr("In"), qsTr("Out")] : []
        values: rx; values2: tx
        chartTitle: qsTr("Network in"); chartTitle2: qsTr("Network out")
        maxValue: 0
        format: function (v) { return Fmt.netRate(v) }
    }
    MeterLine {
        baseObjectName: "meter_drives"
        width: root.width; card: root.card; machine: root.machine
        readonly property bool sized: root.disk.total_gb > 0
        visible: root.machine !== "" ? (("disk" in root.act) && (root.act.disk === null || root.act.disk === undefined || (root.disk.drives && root.disk.drives.length > 0) || sized)) : (sized || root.io !== null)
        title: qsTr("Drives")
        note: {
            if (root.disk.drives && root.disk.drives.length > 0)
                return root.disk.drives.map(function (d) { return qsTr("%1: %2 of %3 GB used").arg(d.name).arg(d.used_gb).arg(d.total_gb) }).join("; ")
            return Words.join([sized ? qsTr("%1 of %2 GB used").arg(root.disk.used_gb).arg(root.disk.total_gb) : "",
                               root.io ? qsTr("read %1, written %2").arg(Fmt.rate(root.io.read_bps || 0)).arg(Fmt.rate(root.io.write_bps || 0)) : ""])
        }
        value: sized ? qsTr("%1 % full").arg(Math.round(root.disk.usage_percent)) : ""
        sub: sized ? qsTr("%1 free").arg(root.disk.total_gb - root.disk.used_gb >= 1024
                        ? qsTr("%1 TB").arg(((root.disk.total_gb - root.disk.used_gb) / 1024).toFixed(1))
                        : qsTr("%1 GB").arg(root.disk.total_gb - root.disk.used_gb)) : ""
        words: root.io ? [qsTr("Read"), qsTr("Written")] : []
        values: root.io ? root.history.diskRead || [] : []
        values2: root.io ? root.history.diskWrite || [] : []
        chartTitle: qsTr("Drives read"); chartTitle2: qsTr("Drives written")
        maxValue: 0
        format: function (v) { return Fmt.rate(v) }
    }
    MeterLine {
        baseObjectName: "meter_temperature"
        width: root.width; card: root.card; machine: root.machine
        visible: root.machine !== "" ? (("thermal" in root.act) && (root.act.thermal === null || root.act.thermal === undefined || root.zones.length > 0)) : root.temps.rest.length > 0
        title: qsTr("Temperatures")
        detail: root.temps.rest.length ? root.temps.rest.map(function (z) { return z.name + " " + Words.temperature(z.temp_c) }).join(", ") : ""
        readonly property var hottest: {
            var h = null
            for (var i = 0; i < root.zones.length; ++i) {
                var t = root.zones[i].temp_c
                if (t === null || t === undefined) continue
                if (h === null || t > h) h = t
            }
            return h
        }
        value: hottest === null ? "" : Math.round(hottest) + " °C"
        sub: root.temps.rest.length && hottest !== null ? qsTr("hottest") : ""
        values: root.history.temp || []
        chartTitle: qsTr("Hottest zone")
        format: function (v) { return Math.round(v) + " °C" }
    }
}
