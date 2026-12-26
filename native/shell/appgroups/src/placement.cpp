// SPDX-License-Identifier: AGPL-3.0-or-later
#include "placement.h"

#include "appgroups.h"

#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QLockFile>
#include <QProcess>
#include <QRegularExpression>
#include <QSaveFile>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

namespace {

QString pciDir()
{
    const QString v = qEnvironmentVariable("TAOS_APPGROUPS_PCI_DIR");
    return v.isEmpty() ? u"/sys/bus/pci/devices"_s : v;
}

QString trimmedFile(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()).trimmed() : QString();
}

constexpr int kPlacementVersion = 2;   // 2: "memory": "none" is a choice (see readPlacementFile)

QString placementPath() { return Engine::dataRoot() + u"/placement.json"_s; }

QJsonObject readPlacementFile()
{
    QFile f(placementPath());
    if (!f.open(QIODevice::ReadOnly))
        return {};
    const QJsonObject doc = QJsonDocument::fromJson(f.readAll()).object();
    QJsonObject apps = doc.value(u"apps"_s).toObject();
    if (doc.value(u"version"_s).toInt() >= kPlacementVersion)
        return apps;
    // Before version 2 the Settings page stored "none" on every apply, also when only the card was changed, and no app
    // in the catalogue had a limit to lift: that "none" meant "nothing set".
    for (auto it = apps.begin(); it != apps.end(); ++it) {
        QJsonObject o = it.value().toObject();
        if (o.value(u"memory"_s).toString() == u"none"_s) {
            o.remove(u"memory"_s);
            it.value() = o;
        }
    }
    return apps;
}

bool writePlacementFile(const QJsonObject &apps, QString *err)
{
    QDir().mkpath(Engine::dataRoot());
    QLockFile lock(placementPath() + u".lock"_s);
    lock.setStaleLockTime(30000);
    if (!lock.tryLock(5000)) {
        *err = u"the placement settings are locked by another taos-appgroups"_s;
        return false;
    }
    QSaveFile f(placementPath());
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(QJsonObject{{u"version"_s, kPlacementVersion}, {u"apps"_s, apps}}).toJson()) < 0 || !f.commit()) {
        *err = u"cannot write %1"_s.arg(placementPath());
        return false;
    }
    return true;
}

} // namespace

bool validPci(const QString &s)
{
    static const QRegularExpression re(u"\\A[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\\.[0-7]\\z"_s);
    return re.match(s).hasMatch();
}

bool validMemoryLimit(const QString &s)
{
    static const QRegularExpression re(u"\\A[1-9][0-9]{0,6}(MiB|GiB)\\z"_s);
    return re.match(s).hasMatch();
}

// Incus's own table (shared/units ParseByteSizeString), and its share of the computer's memory ("50%").
qint64 memoryBytes(const QString &limit)
{
    static const QRegularExpression re(u"\\A([0-9]{1,19})(| bytes|B|[kMGTPE]B|[KMGTPE]iB|%)\\z"_s);
    const QRegularExpressionMatch m = re.match(limit);
    bool ok = false;
    qint64 n = m.captured(1).toLongLong(&ok);
    if (!m.hasMatch() || !ok || n <= 0)
        return -1;
    const QString unit = m.captured(2);
    if (unit == u"%"_s) {
        const QString path = qEnvironmentVariable("TAOS_APPGROUPS_MEMINFO", u"/proc/meminfo"_s);
        static const QRegularExpression total(u"(?:\\A|\\n)MemTotal:\\s+([0-9]+) kB"_s);
        const qint64 kib = total.match(trimmedFile(path)).captured(1).toLongLong();
        return kib > 0 && n <= 100 ? kib * 1024 / 100 * n : -1;
    }
    const int power = unit.size() < 2 || unit == u" bytes"_s ? 0 : int(u"KMGTPE"_s.indexOf(unit.at(0).toUpper())) + 1;
    for (int i = 0; i < power; ++i)
        if (__builtin_mul_overflow(n, qint64(unit.endsWith(u"iB"_s) ? 1024 : 1000), &n))
            return -1;
    return n;
}

QJsonValue memoryMibJson(const QString &limit)
{
    if (limit.isEmpty())
        return QJsonValue(QJsonValue::Null);
    const qint64 bytes = memoryBytes(limit);
    return bytes < 0 ? qint64(-1) : qMax<qint64>(1, qRound64(double(bytes) / (1024 * 1024)));
}

QString computeDeviceName(const QString &pci)
{
    QString n = pci;
    n.replace(u':', u'-').replace(u'.', u'-');
    return u"gpu-compute-"_s + n;
}

bool isComputeDeviceName(const QString &name) { return name.startsWith(u"gpu-compute-"_s); }

QString normalizePci(const QString &busId)
{
    static const QRegularExpression re(u"\\A([0-9a-fA-F]{4,8}):([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\\.([0-7])\\z"_s);
    const QRegularExpressionMatch m = re.match(busId.trimmed());
    if (!m.hasMatch())
        return {};
    return (m.captured(1).right(4) + u':' + m.captured(2) + u':' + m.captured(3) + u'.' + m.captured(4)).toLower();
}

QStringList computeCards()
{
    // Every display or 3D controller on the machine, whatever vendor: NVIDIA (0x10de), AMD (0x1002), Intel (0x8086)
    // and any other. A compute card is passed to a group by PCI address (gpu-compute), so the vendor does not
    // decide whether one can be used: the host's driver does (see README: ROCm/oneAPI need /dev/kfd and the render
    // node, which the group gets through the gpu-compute device's pci). 0x03xxxx is the display/3D class.
    QStringList cards;
    const QDir dir(pciDir());
    for (const QString &name : dir.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
        if (!validPci(name))
            continue;
        const QString cls = trimmedFile(dir.absoluteFilePath(name) + u"/class"_s);
        if (cls.startsWith(u"0x03"_s))
            cards << name;
    }
    return cards;
}

bool isNvidiaCard(const QString &pci)
{
    // Kept as the driver's own card check: the NVIDIA vendor, display or 3D class. It is no longer what a placement
    // accepts (see computeCards); this is for callers that mean NVIDIA specifically.
    return validPci(pci) && trimmedFile(pciDir() + u"/"_s + pci + u"/vendor"_s) == u"0x10de"_s
           && trimmedFile(pciDir() + u"/"_s + pci + u"/class"_s).startsWith(u"0x03"_s);
}

QList<LocalCard> localCards()
{
    QList<LocalCard> cards;
    for (const QString &pci : computeCards())
        cards.append(LocalCard{pci, {}, {}, -1});
    if (cards.isEmpty())
        return cards;
    // The driver's own tool when there is one: memory first (the default card is chosen by it), then the card's id
    // and name. It answers for NVIDIA only, so the rest keep empty fields (never guessed).
    QString smi = qEnvironmentVariable("TAOS_APPGROUPS_NVIDIA_SMI");
    if (smi.isEmpty())
        smi = u"nvidia-smi"_s;
    QProcess p;
    p.start(smi, {u"--query-gpu=pci.bus_id,memory.total,uuid,name"_s, u"--format=csv,noheader,nounits"_s});
    if (!p.waitForStarted(3000) || !p.waitForFinished(15000) || p.exitStatus() != QProcess::NormalExit || p.exitCode() != 0)
        return cards;
    for (const QString &line : QString::fromUtf8(p.readAllStandardOutput()).split(u'\n', Qt::SkipEmptyParts)) {
        const QString pci = normalizePci(line.section(u',', 0, 0));
        for (LocalCard &c : cards) {
            if (pci.isEmpty() || c.pci != pci)
                continue;
            bool ok = false;
            const qint64 mem = line.section(u',', 1, 1).trimmed().toLongLong(&ok);
            c.memoryMiB = ok ? mem : -1;
            c.uuid = line.section(u',', 2, 2).trimmed();
            c.name = line.section(u',', 3).trimmed();
        }
    }
    return cards;
}

QJsonArray localCardsJson()
{
    QJsonArray a;
    for (const LocalCard &c : localCards())
        a.append(QJsonObject{{u"pci"_s, c.pci}, {u"uuid"_s, c.uuid}, {u"name"_s, c.name},
                             {u"memory_mib"_s, c.memoryMiB < 0 ? QJsonValue(QJsonValue::Null) : QJsonValue(c.memoryMiB)}});
    return a;
}

QString defaultComputeCard(QString *why)
{
    const QList<LocalCard> present = localCards();
    if (present.isEmpty()) {
        *why = u"no graphics card was found on this computer"_s;
        return {};
    }
    QString best;
    qint64 bestMem = -1;
    for (const LocalCard &c : present) {
        if (c.memoryMiB > bestMem) {
            best = c.pci;
            bestMem = c.memoryMiB;
        }
    }
    if (!best.isEmpty())
        return best;
    // memory figures come from the driver and only for NVIDIA; without them the first card (sysfs order) is used,
    // never a guess about which is bigger
    if (present.size() == 1)
        return present.first().pci;
    *why = u"cannot tell which graphics card has the most video memory (the driver gave no answer); choose one with: taos-appgroups placement set <app-id> --gpu <pci address>"_s;
    return {};
}

namespace {
// {"gpus": [..]}, or {"gpu": ".."} as the first version wrote it. A value that does not validate is dropped: a file
// edited by hand is not trusted.
QStringList gpusOf(const QJsonObject &o)
{
    QStringList raw;
    if (o.value(u"gpus"_s).isArray())
        for (const QJsonValue &v : o.value(u"gpus"_s).toArray())
            raw << v.toString();
    else if (o.value(u"gpu"_s).isString())
        raw << o.value(u"gpu"_s).toString();
    QStringList out;
    for (const QString &g : raw)
        if (validPci(g) && !out.contains(g))
            out << g;
    return out;
}

QJsonObject placementRecord(const AppPlacement &p)
{
    QJsonObject o;
    if (!p.gpus.isEmpty())
        o[u"gpus"_s] = QJsonArray::fromStringList(p.gpus);
    if (!p.memory.isEmpty())
        o[u"memory"_s] = p.memory;
    return o;
}
} // namespace

QJsonObject allPlacements()
{
    QJsonObject out;
    const QJsonObject apps = readPlacementFile();
    for (auto it = apps.begin(); it != apps.end(); ++it) {
        const QJsonObject o = placementRecord(placementOf(it.key()));
        if (!o.isEmpty())
            out[it.key()] = o;
    }
    return out;
}

AppPlacement placementOf(const QString &appId)
{
    const QJsonObject o = readPlacementFile().value(appId).toObject();
    AppPlacement p;
    p.gpus = gpusOf(o);
    p.memory = o.value(u"memory"_s).toString();
    if (!p.memory.isEmpty() && p.memory != u"none"_s && !validMemoryLimit(p.memory))
        p.memory.clear();
    return p;
}

bool setPlacement(const QString &appId, const AppPlacement &p, QString *err)
{
    QJsonObject apps = readPlacementFile();
    const QJsonObject o = placementRecord(p);
    if (o.isEmpty())
        apps.remove(appId);
    else
        apps[appId] = o;
    return writePlacementFile(apps, err);
}

bool clearPlacement(const QString &appId, QString *err) { return setPlacement(appId, {}, err); }

Result chooseCards(const Manifest &m, const QStringList &gpus, QStringList *cards)
{
    if (gpus == QStringList{u"auto"_s}) {
        cards->clear();
        return {};
    }
    QStringList chosen;
    for (const QString &gpu : gpus) {
        if (!validPci(gpu))
            return Result::fail(ExitUsage, u"--gpu takes PCI addresses such as 0000:01:00.0 (repeat it for several cards), or auto alone"_s);
        if (!m.grants.gpuCompute)
            return Result::fail(ExitRefused, u"%1 does not ask for the gpu-compute grant, so it has no graphics card to choose"_s.arg(m.name));
        if (!computeCards().contains(gpu))
            return Result::fail(ExitRefused, u"%1 is not a graphics card on this computer"_s.arg(gpu));
        if (!chosen.contains(gpu))
            chosen << gpu;
    }
    if (!gpus.isEmpty())
        *cards = chosen;
    return {};
}

QString largerMemory(const QString &a, const QString &b)
{
    if (a.isEmpty())
        return b;
    if (b.isEmpty())
        return a;
    if (a == u"none"_s || b == u"none"_s)
        return u"none"_s;
    const qint64 x = memoryBytes(a), y = memoryBytes(b);
    return x >= 0 && (y < 0 || y > x) ? b : a;
}

} // namespace TaosAppGroups
