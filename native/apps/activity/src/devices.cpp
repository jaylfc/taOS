// SPDX-License-Identifier: AGPL-3.0-or-later
#include "devices.h"

#include <cmath>

using namespace Qt::StringLiterals;

namespace Taos::Activity {
namespace {

QVariantList asList(const QVariant &v)
{
    return v.typeId() == QMetaType::QVariantList ? v.toList() : QVariantList();
}

QVariantMap asMap(const QVariant &v)
{
    return v.typeId() == QMetaType::QVariantMap ? v.toMap() : QVariantMap();
}

double toGb(double bytes)
{
    return std::round(bytes / (1024.0 * 1024.0 * 1024.0));
}

QVariant numOrNull(const QVariant &v)
{
    if (!v.isValid() || v.isNull())
        return {};
    if (v.typeId() == QMetaType::Double || v.typeId() == QMetaType::Float
        || v.typeId() == QMetaType::Int || v.typeId() == QMetaType::LongLong
        || v.typeId() == QMetaType::UInt || v.typeId() == QMetaType::ULongLong) {
        const double d = v.toDouble();
        return std::isfinite(d) ? QVariant(d) : QVariant();
    }
    return {};
}

QVariant convertDisk(const QVariant &diskVar)
{
    if (diskVar.isNull() || !diskVar.isValid())
        return QVariant();
    if (diskVar.typeId() != QMetaType::QVariantList)
        return QVariant();
    const QVariantList list = asList(diskVar);
    if (list.isEmpty())
        return QVariantList(); // empty list -> no line
    QVariantList drives;
    double totalBytes = 0;
    double usedBytes = 0;
    for (const QVariant &v : list) {
        const QVariantMap e = asMap(v);
        const QVariant usedV = numOrNull(e.value(u"used"_s));
        const QVariant totalV = numOrNull(e.value(u"total"_s));
        if (!usedV.isValid() || !totalV.isValid())
            continue;
        const double used = usedV.toDouble();
        const double total = totalV.toDouble();
        usedBytes += used;
        totalBytes += total;
        QVariantMap d;
        d[u"name"_s] = e.value(u"name"_s).toString();
        d[u"used_gb"_s] = toGb(used);
        d[u"total_gb"_s] = toGb(total);
        drives << d;
    }
    QVariantMap disk;
    disk[u"total_gb"_s] = toGb(totalBytes);
    disk[u"used_gb"_s] = toGb(usedBytes);
    disk[u"usage_percent"_s] = totalBytes > 0 ? QVariant(usedBytes / totalBytes * 100.0) : QVariant();
    disk[u"io_rate"_s] = QVariant();
    disk[u"drives"_s] = drives;
    return disk;
}

QVariantMap convertGpu(const QVariantMap &g, int index)
{
    QVariantMap n;
    n[u"index"_s] = g.contains(u"index"_s) ? g.value(u"index"_s) : index;
    n[u"model"_s] = g.value(u"model"_s).toString();
    n[u"type"_s] = g.value(u"type"_s).toString();
    n[u"loadPercent"_s] = g.contains(u"load"_s) ? g.value(u"load"_s) : QVariant();
    const QVariantMap vram = asMap(g.value(u"vram"_s));
    n[u"vramPercent"_s] = vram.contains(u"percent"_s) ? vram.value(u"percent"_s) : QVariant();
    n[u"vramUsedMb"_s] = vram.contains(u"used_mb"_s) ? vram.value(u"used_mb"_s) : QVariant();
    n[u"vramTotalMb"_s] = vram.contains(u"total_mb"_s) ? vram.value(u"total_mb"_s) : QVariant();
    n[u"temperature"_s] = g.contains(u"temperature"_s) ? g.value(u"temperature"_s) : QVariant();
    n[u"watts"_s] = g.contains(u"watts"_s) ? g.value(u"watts"_s) : QVariant();
    if (g.contains(u"freq_hz"_s))
        n[u"freqHz"_s] = g.value(u"freq_hz"_s);
    if (g.contains(u"freq_max_hz"_s))
        n[u"freqMaxHz"_s] = g.value(u"freq_max_hz"_s);
    if (g.contains(u"shared_memory"_s))
        n[u"sharedMemory"_s] = g.value(u"shared_memory"_s);
    return n;
}

QVariant convertGpus(const QVariant &gpusVar)
{
    if (gpusVar.isNull() || !gpusVar.isValid())
        return QVariant();
    if (gpusVar.typeId() != QMetaType::QVariantList)
        return QVariant();
    const QVariantList src = asList(gpusVar);
    if (src.isEmpty())
        return QVariantList();
    QVariantList out;
    for (int i = 0; i < src.size(); ++i)
        out << convertGpu(asMap(src.at(i)), i);
    return out;
}

QVariant convertNetwork(const QVariant &netVar)
{
    if (netVar.isNull() || !netVar.isValid())
        return QVariant();
    if (netVar.typeId() != QMetaType::QVariantList)
        return QVariant();
    const QVariantList list = asList(netVar);
    if (list.isEmpty())
        return QVariantList();
    QVariantList out;
    for (const QVariant &v : list) {
        const QVariantMap e = asMap(v);
        QVariantMap n;
        n[u"name"_s] = e.value(u"name"_s).toString();
        n[u"rx_bps"_s] = e.contains(u"rx_bps"_s) ? e.value(u"rx_bps"_s) : QVariant();
        n[u"tx_bps"_s] = e.contains(u"tx_bps"_s) ? e.value(u"tx_bps"_s) : QVariant();
        out << n;
    }
    return out;
}

QVariant convertThermal(const QVariant &v)
{
    if (v.isNull() || !v.isValid())
        return QVariant();
    if (v.typeId() != QMetaType::QVariantList)
        return QVariant();
    const QVariantList list = asList(v);
    if (list.isEmpty())
        return QVariantList();
    return list;
}

QVariant convertBlock(const QVariant &v)
{
    if (v.isNull() || !v.isValid())
        return {};
    if (v.typeId() != QMetaType::QVariantMap)
        return {};
    return asMap(v);
}

} // namespace

QVariantMap Devices::convert(const QVariantMap &device)
{
    QVariantMap out;
    out[u"hardware"_s] = asMap(device.value(u"hardware"_s));
    const QVariant stats = device.value(u"stats"_s);
    if (!stats.isValid() || stats.isNull()) {
        out[u"activity"_s] = QVariant();
        out[u"gpus"_s] = QVariantList();
        out[u"history"_s] = QVariantMap();
        return out;
    }
    const QVariantMap s = asMap(stats);
    QVariantMap act;
    if (s.contains(u"cpu"_s))
        act[u"cpu"_s] = convertBlock(s.value(u"cpu"_s));
    if (s.contains(u"memory"_s))
        act[u"memory"_s] = convertBlock(s.value(u"memory"_s));
    if (s.contains(u"npu"_s))
        act[u"npu"_s] = convertBlock(s.value(u"npu"_s));
    if (s.contains(u"gpus"_s))
        act[u"gpus"_s] = convertGpus(s.value(u"gpus"_s));
    if (s.contains(u"thermal"_s))
        act[u"thermal"_s] = convertThermal(s.value(u"thermal"_s));
    if (s.contains(u"disk"_s))
        act[u"disk"_s] = convertDisk(s.value(u"disk"_s));
    if (s.contains(u"network"_s))
        act[u"network"_s] = convertNetwork(s.value(u"network"_s));
    out[u"activity"_s] = act;
    const QVariant g = act.value(u"gpus"_s);
    out[u"gpus"_s] = g.typeId() == QMetaType::QVariantList ? g.toList() : QVariantList();
    out[u"history"_s] = QVariantMap();
    return out;
}

} // namespace Taos::Activity
