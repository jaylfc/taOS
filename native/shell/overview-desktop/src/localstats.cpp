// SPDX-License-Identifier: AGPL-3.0-or-later
#include "localstats.h"

#include <QFile>
#include <QSet>
#include <QStorageInfo>
#include <QSysInfo>
#include <QThread>
#include <QVariantMap>
#include <memory>

static QByteArray slurp(const QString &p) {
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}

LocalStats::LocalStats(QObject *parent) : QObject(parent), m_host(QSysInfo::machineHostName()) {
    const QString r = qEnvironmentVariable("TAOS_OVD_PROC_ROOT");
    if (!r.isEmpty()) m_root = r;
    m_timer.setInterval(2000);
    m_diskTimer.setInterval(30000);
    connect(&m_timer, &QTimer::timeout, this, &LocalStats::tick);
    connect(&m_diskTimer, &QTimer::timeout, this, &LocalStats::tickDisks);
}

void LocalStats::setActive(bool on) {
    if (on == m_timer.isActive()) return;
    if (on) {
        m_haveLast = false;
        tick();
        tickDisks();
        m_timer.start();
        m_diskTimer.start();
    } else {
        m_timer.stop();
        m_diskTimer.stop();
    }
}

bool LocalStats::parseCpu(const QByteArray &stat, Cpu *out, int *cores) {
    int n = 0;
    bool found = false;
    for (const QByteArray &line : stat.split('\n')) {
        if (line.startsWith("cpu ")) {
            const QList<QByteArray> f = line.simplified().split(' ');
            if (f.size() < 5) return false;
            quint64 total = 0;
            for (int i = 1; i < f.size(); ++i) total += f.at(i).toULongLong();
            // idle + iowait are not busy
            const quint64 idle = f.at(4).toULongLong() + (f.size() > 5 ? f.at(5).toULongLong() : 0);
            out->total = total;
            out->busy = total - idle;
            found = true;
        } else if (line.startsWith("cpu")) {
            ++n;
        }
    }
    if (cores) *cores = n;
    return found;
}

bool LocalStats::parseMem(const QByteArray &mi, double *used, double *total) {
    double t = -1, a = -1;
    for (const QByteArray &line : mi.split('\n')) {
        const QList<QByteArray> f = line.simplified().split(' ');
        if (f.size() < 2) continue;
        if (f.at(0) == "MemTotal:") t = f.at(1).toDouble() * 1024;
        else if (f.at(0) == "MemAvailable:") a = f.at(1).toDouble() * 1024;
    }
    if (t <= 0 || a < 0) return false;
    *total = t;
    *used = t - a;
    return true;
}

void LocalStats::tick() {
    Cpu c;
    int cores = 0;
    if (parseCpu(slurp(m_root + QStringLiteral("/stat")), &c, &cores)) {
        m_cores = cores;
        if (m_haveLast && c.total > m_last.total)
            m_cpu = 100.0 * double(c.busy - m_last.busy) / double(c.total - m_last.total);
        m_last = c;
        m_haveLast = true;
    } else {
        m_cpu = -1;
    }
    if (!parseMem(slurp(m_root + QStringLiteral("/meminfo")), &m_memUsed, &m_memTotal)) m_memUsed = m_memTotal = -1;
    const QList<QByteArray> la = slurp(m_root + QStringLiteral("/loadavg")).split(' ');
    m_load1 = la.isEmpty() || la.first().isEmpty() ? -1 : la.first().toDouble();
    const QList<QByteArray> up = slurp(m_root + QStringLiteral("/uptime")).split(' ');
    m_uptime = up.isEmpty() || up.first().isEmpty() ? -1 : up.first().toDouble();
    emit changed();
}

bool LocalStats::showMount(const QString &device, const QString &fs, const QString &path) {
    static const QSet<QString> pseudo = {
        QStringLiteral("tmpfs"), QStringLiteral("devtmpfs"), QStringLiteral("overlay"), QStringLiteral("squashfs"),
        QStringLiteral("efivarfs"), QStringLiteral("proc"), QStringLiteral("sysfs"), QStringLiteral("cgroup2"),
        QStringLiteral("fuse.portal"), QStringLiteral("fuse.lxcfs"), QStringLiteral("nsfs"), QStringLiteral("ramfs")};
    if (pseudo.contains(fs)) return false;
    if (!device.startsWith(QLatin1String("/dev/"))) return false;
    if (device.startsWith(QLatin1String("/dev/loop"))) return false;
    if (path == QLatin1String("/boot") || path.startsWith(QLatin1String("/boot/"))) return false;
    if (path.startsWith(QLatin1String("/snap/")) || path.startsWith(QLatin1String("/var/lib/"))) return false;
    return true;
}

QVariantList LocalStats::readDisks() {
    QVariantList out;
    QSet<QString> seen;
    for (const QStorageInfo &s : QStorageInfo::mountedVolumes()) {
        if (!s.isValid() || !s.isReady()) continue;
        const QString dev = QString::fromLocal8Bit(s.device());
        const QString fs = QString::fromLocal8Bit(s.fileSystemType());
        const QString path = s.rootPath();
        if (!showMount(dev, fs, path) || seen.contains(dev)) continue;
        seen.insert(dev);
        const double total = double(s.bytesTotal());
        if (total <= 0) continue;
        const double used = total - double(s.bytesFree());
        QVariantMap m;
        m.insert(QStringLiteral("path"), path);
        m.insert(QStringLiteral("device"), dev);
        m.insert(QStringLiteral("fs"), fs);
        m.insert(QStringLiteral("used"), used);
        m.insert(QStringLiteral("total"), total);
        m.insert(QStringLiteral("percent"), 100.0 * used / total);
        m.insert(QStringLiteral("readOnly"), s.isReadOnly());
        out << m;
    }
    std::sort(out.begin(), out.end(), [](const QVariant &a, const QVariant &b) {
        const QString pa = a.toMap().value(QStringLiteral("path")).toString(), pb = b.toMap().value(QStringLiteral("path")).toString();
        if (pa == QLatin1String("/")) return pb != QLatin1String("/");
        if (pb == QLatin1String("/")) return false;
        return pa < pb;
    });
    return out;
}

// statvfs on a wedged filesystem (a stuck network or NTFS mount) can block for ever: read the disks on a
// worker thread, one read in flight; a read that never returns only stops disk updates, never the board.
// The worker writes only to a shared result; QThread::finished delivers it on the GUI thread and disconnects
// automatically if LocalStats is destroyed first.
void LocalStats::tickDisks() {
    if (m_diskBusy) return;
    m_diskBusy = true;
    auto result = std::make_shared<QVariantList>();
    QThread *t = QThread::create([result] {
        *result = readDisks();
    });
    connect(t, &QThread::finished, this, [this, result] {
        m_diskBusy = false;
        if (*result == m_disks) return;
        m_disks = *result;
        emit disksChanged();
    });
    connect(t, &QThread::finished, t, &QObject::deleteLater);
    t->start();
}
