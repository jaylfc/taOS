// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QTimer>
#include <QVariantList>

// This machine, read locally (the controller may be another computer): CPU from /proc/stat deltas, memory
// from /proc/meminfo, uptime, load and the mounted disks. Runs only while active (the board is visible).
// A value that could not be read is -1 and the face says "Not available", never 0.
class LocalStats : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString hostname READ hostname CONSTANT)
    Q_PROPERTY(double cpuPercent READ cpuPercent NOTIFY changed)
    Q_PROPERTY(int cores READ cores NOTIFY changed)
    Q_PROPERTY(double load1 READ load1 NOTIFY changed)
    Q_PROPERTY(double memUsedBytes READ memUsedBytes NOTIFY changed)
    Q_PROPERTY(double memTotalBytes READ memTotalBytes NOTIFY changed)
    Q_PROPERTY(double uptimeSecs READ uptimeSecs NOTIFY changed)
    Q_PROPERTY(QVariantList disks READ disks NOTIFY disksChanged)
public:
    struct Cpu { quint64 busy = 0, total = 0; };
    explicit LocalStats(QObject *parent = nullptr);
    void setActive(bool on);
    QString hostname() const { return m_host; }
    double cpuPercent() const { return m_cpu; }
    int cores() const { return m_cores; }
    double load1() const { return m_load1; }
    double memUsedBytes() const { return m_memUsed; }
    double memTotalBytes() const { return m_memTotal; }
    double uptimeSecs() const { return m_uptime; }
    QVariantList disks() const { return m_disks; }

    // Pure parsers (tested on fixtures).
    static bool parseCpu(const QByteArray &procStat, Cpu *out, int *cores);
    static bool parseMem(const QByteArray &meminfo, double *used, double *total);
    // One row per real mounted filesystem: {path, device, fs, used, total, percent}. Pseudo filesystems,
    // /boot and duplicates of the same device are left out.
    static QVariantList readDisks();
    static bool showMount(const QString &device, const QString &fs, const QString &path);
    // Root (env TAOS_OVD_PROC_ROOT) so tests can point at fixtures.
    void setProcRoot(const QString &root) { m_root = root; }
public slots:
    void tick();
    void tickDisks();
signals:
    void changed();
    void disksChanged();
private:
    QString m_root = QStringLiteral("/proc");
    QString m_host;
    QTimer m_timer, m_diskTimer;
    Cpu m_last;
    bool m_haveLast = false;
    double m_cpu = -1, m_load1 = -1, m_memUsed = -1, m_memTotal = -1, m_uptime = -1;
    int m_cores = 0;
    bool m_diskBusy = false;
    QVariantList m_disks;
};
