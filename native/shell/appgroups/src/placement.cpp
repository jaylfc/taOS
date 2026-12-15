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

QString placementPath() { return Engine::dataRoot() + u"/placement.json"_s; }

QJsonObject readPlacementFile()
{
    QFile f(placementPath());
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QJsonDocument::fromJson(f.readAll()).object().value(u"apps"_s).toObject();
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
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(QJsonObject{{u"apps"_s, apps}}).toJson()) < 0 || !f.commit()) {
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

qint64 memoryMiB(const QString &limit)
{
    if (!validMemoryLimit(limit))
        return -1;
    const qint64 n = limit.chopped(3).toLongLong();
    return limit.endsWith(u"GiB"_s) ? n * 1024 : n;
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

QStringList nvidiaCards()
{
    QStringList cards;
    const QDir dir(pciDir());
    for (const QString &name : dir.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
        if (!validPci(name))
            continue;
        const QString cls = trimmedFile(dir.absoluteFilePath(name) + u"/class"_s);
        // 0x03xxxx: display controllers (VGA 0300, 3D controller 0302 on compute-only cards)
        if (trimmedFile(dir.absoluteFilePath(name) + u"/vendor"_s) == u"0x10de"_s && cls.startsWith(u"0x03"_s))
            cards << name;
    }
    return cards;
}

bool isNvidiaCard(const QString &pci) { return validPci(pci) && nvidiaCards().contains(pci); }

QString defaultComputeCard(QString *why)
{
    const QStringList present = nvidiaCards();
    if (present.isEmpty()) {
        *why = u"no NVIDIA graphics card was found on this computer"_s;
        return {};
    }
    // video memory per card, from the driver's own tool
    QString smi = qEnvironmentVariable("TAOS_APPGROUPS_NVIDIA_SMI");
    if (smi.isEmpty())
        smi = u"nvidia-smi"_s;
    QProcess p;
    p.start(smi, {u"--query-gpu=pci.bus_id,memory.total"_s, u"--format=csv,noheader,nounits"_s});
    QString best;
    qint64 bestMem = -1;
    if (p.waitForStarted(3000) && p.waitForFinished(15000) && p.exitStatus() == QProcess::NormalExit && p.exitCode() == 0) {
        for (const QString &line : QString::fromUtf8(p.readAllStandardOutput()).split(u'\n', Qt::SkipEmptyParts)) {
            const QString pci = normalizePci(line.section(u',', 0, 0));
            bool ok = false;
            const qint64 mem = line.section(u',', 1, 1).trimmed().toLongLong(&ok);
            if (!ok || pci.isEmpty() || !present.contains(pci))
                continue;
            if (mem > bestMem) {
                best = pci;
                bestMem = mem;
            }
        }
    }
    if (!best.isEmpty())
        return best;
    if (present.size() == 1)
        return present.first();
    *why = u"cannot tell which GPU has the most video memory (nvidia-smi gave no answer); choose one with: taos-appgroups placement set <app-id> --gpu <pci address>"_s;
    return {};
}

QJsonObject allPlacements() { return readPlacementFile(); }

AppPlacement placementOf(const QString &appId)
{
    const QJsonObject o = readPlacementFile().value(appId).toObject();
    AppPlacement p;
    p.gpu = o.value(u"gpu"_s).toString();
    p.memory = o.value(u"memory"_s).toString();
    // A file edited by hand is not trusted: a value that does not validate is treated as unset.
    if (!p.gpu.isEmpty() && !validPci(p.gpu))
        p.gpu.clear();
    if (!p.memory.isEmpty() && p.memory != u"none"_s && !validMemoryLimit(p.memory))
        p.memory.clear();
    return p;
}

bool setPlacement(const QString &appId, const AppPlacement &p, QString *err)
{
    QJsonObject apps = readPlacementFile();
    QJsonObject o;
    if (!p.gpu.isEmpty())
        o[u"gpu"_s] = p.gpu;
    if (!p.memory.isEmpty())
        o[u"memory"_s] = p.memory;
    if (o.isEmpty())
        apps.remove(appId);
    else
        apps[appId] = o;
    return writePlacementFile(apps, err);
}

bool clearPlacement(const QString &appId, QString *err) { return setPlacement(appId, {}, err); }

QString largerMemory(const QString &a, const QString &b)
{
    if (a.isEmpty())
        return b;
    if (b.isEmpty())
        return a;
    return memoryMiB(b) > memoryMiB(a) ? b : a;
}

} // namespace TaosAppGroups
