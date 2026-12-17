// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gpus.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QVariantMap>

static QString readText(const QString &p) {
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? QString::fromLatin1(f.readAll()).trimmed() : QString();
}
static double readNum(const QString &p) {
    bool ok = false;
    const double v = readText(p).toDouble(&ok);
    return ok ? v : -1;
}

Gpus::Gpus(QObject *parent) : QObject(parent) {
    m_root = qEnvironmentVariable("TAOS_OVD_DRM_ROOT");
    if (m_root.isEmpty()) m_root = QStringLiteral("/sys/class/drm");
    m_haveSmi = !QStandardPaths::findExecutable(QStringLiteral("nvidia-smi")).isEmpty()
                && qEnvironmentVariable("TAOS_OVD_NO_NVIDIA_SMI") != QLatin1String("1");
    m_timer.setInterval(5000);
    connect(&m_timer, &QTimer::timeout, this, &Gpus::tick);
    connect(&m_smi, &QProcess::finished, this, [this](int code, QProcess::ExitStatus st) {
        if (st == QProcess::NormalExit && code == 0) applyNvidiaSmi(m_smi.readAllStandardOutput(), &m_cards);
        emit changed();
    });
    m_cards = scan(m_root);
}

QString Gpus::vendorName(const QString &id) {
    if (id == QLatin1String("0x10de")) return QStringLiteral("NVIDIA");
    if (id == QLatin1String("0x1002")) return QStringLiteral("AMD");
    if (id == QLatin1String("0x8086")) return QStringLiteral("Intel");
    return QStringLiteral("Graphics");
}

QString Gpus::normalisePci(const QString &busId) {
    QString s = busId.trimmed().toLower();
    // nvidia-smi pads the domain to 8 digits
    static const QRegularExpression re(QStringLiteral("^0*([0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\\.[0-7])$"));
    const auto m = re.match(s);
    return m.hasMatch() ? m.captured(1) : s;
}

QVector<Gpus::Card> Gpus::scan(const QString &root) {
    QVector<Card> out;
    static const QRegularExpression cardRe(QStringLiteral("^card[0-9]+$"));
    const QStringList entries = QDir(root).entryList(QDir::Dirs | QDir::NoDotAndDotDot | QDir::System, QDir::Name);
    for (const QString &e : entries) {
        if (!cardRe.match(e).hasMatch()) continue;
        const QString dev = root + QLatin1Char('/') + e + QStringLiteral("/device");
        const QString vendor = readText(dev + QStringLiteral("/vendor"));
        if (vendor.isEmpty()) continue;                  // not a PCI device (a virtual or platform card)
        Card c;
        c.vendorId = vendor.toLower();
        c.vendor = vendorName(c.vendorId);
        c.pci = normalisePci(QFileInfo(QFileInfo(dev).canonicalFilePath()).fileName());
        c.driver = QFileInfo(QFileInfo(dev + QStringLiteral("/driver")).canonicalFilePath()).fileName();
        for (const QString &conn : QDir(root).entryList({e + QStringLiteral("-*")}, QDir::Dirs | QDir::System))
            if (readText(root + QLatin1Char('/') + conn + QStringLiteral("/status")) == QLatin1String("connected")) c.display = true;
        if (c.vendorId == QLatin1String("0x1002")) {
            c.busy = readNum(dev + QStringLiteral("/gpu_busy_percent"));
            c.vramUsed = readNum(dev + QStringLiteral("/mem_info_vram_used"));
            c.vramTotal = readNum(dev + QStringLiteral("/mem_info_vram_total"));
        } else if (c.vendorId == QLatin1String("0x8086")) {
            const QString base = root + QLatin1Char('/') + e;
            c.freqMhz = readNum(base + QStringLiteral("/gt_act_freq_mhz"));
            if (c.freqMhz < 0) c.freqMhz = readNum(base + QStringLiteral("/gt_cur_freq_mhz"));
            c.freqMaxMhz = readNum(base + QStringLiteral("/gt_max_freq_mhz"));
        }
        out << c;
    }
    return out;
}

void Gpus::applyNvidiaSmi(const QByteArray &csv, QVector<Card> *cards) {
    for (const QByteArray &raw : csv.split('\n')) {
        const QStringList f = QString::fromUtf8(raw).split(QLatin1Char(','));
        if (f.size() < 6) continue;
        const QString pci = normalisePci(f.at(0));
        auto num = [&](int i) { bool ok = false; const double v = f.at(i).trimmed().toDouble(&ok); return ok ? v : -1.0; };
        for (Card &c : *cards) {
            if (c.pci != pci) continue;
            c.name = f.at(1).trimmed();
            c.busy = num(2);
            c.vramUsed = num(3) >= 0 ? num(3) * 1024 * 1024 : -1;
            c.vramTotal = num(4) >= 0 ? num(4) * 1024 * 1024 : -1;
            c.tempC = num(5);
        }
    }
}

void Gpus::setNames(const QHash<QString, QString> &byPci) {
    if (byPci == m_names) return;
    m_names = byPci;
    emit changed();
}

void Gpus::setActive(bool on) {
    if (on == m_timer.isActive()) return;
    if (on) { tick(); m_timer.start(); }
    else m_timer.stop();
}

void Gpus::tick() {
    // A query still running after a whole interval is hung (a driver in trouble): stop it, try next time.
    if (m_smi.state() != QProcess::NotRunning) { m_smi.kill(); return; }
    // Keep the last NVIDIA numbers until the next answer: rescanning sysfs does not reset them.
    QVector<Card> fresh = scan(m_root);
    for (Card &c : fresh)
        for (const Card &o : std::as_const(m_cards))
            if (o.pci == c.pci && c.vendorId == QLatin1String("0x10de")) {
                c.name = o.name; c.busy = o.busy; c.vramUsed = o.vramUsed; c.vramTotal = o.vramTotal; c.tempC = o.tempC;
            }
    m_cards = fresh;
    bool anyNvidia = false;
    for (const Card &c : std::as_const(m_cards)) anyNvidia |= c.vendorId == QLatin1String("0x10de");
    const QString fixture = qEnvironmentVariable("TAOS_OVD_NVIDIA_SMI_FIXTURE");
    if (anyNvidia && !fixture.isEmpty()) {
        QFile f(fixture);
        if (f.open(QIODevice::ReadOnly)) applyNvidiaSmi(f.readAll(), &m_cards);
    } else if (anyNvidia && m_haveSmi) {
        m_smi.start(QStringLiteral("nvidia-smi"),
                    {QStringLiteral("--query-gpu=pci.bus_id,name,utilization.gpu,memory.used,memory.total,temperature.gpu"),
                     QStringLiteral("--format=csv,noheader,nounits")});
        return;   // changed() comes with the answer
    }
    emit changed();
}

QVariantList Gpus::cards() const {
    QVariantList out;
    for (const Card &c : m_cards) {
        QVariantMap m;
        QString name = c.name;
        if (name.isEmpty()) name = m_names.value(c.pci);
        if (name.isEmpty()) name = c.vendor == QLatin1String("Graphics") ? QStringLiteral("Graphics card") : c.vendor + QStringLiteral(" graphics");
        m.insert(QStringLiteral("pci"), c.pci);
        m.insert(QStringLiteral("vendor"), c.vendor);
        m.insert(QStringLiteral("driver"), c.driver);
        m.insert(QStringLiteral("name"), name);
        m.insert(QStringLiteral("display"), c.display);
        m.insert(QStringLiteral("busy"), c.busy);
        m.insert(QStringLiteral("vramUsed"), c.vramUsed);
        m.insert(QStringLiteral("vramTotal"), c.vramTotal);
        m.insert(QStringLiteral("tempC"), c.tempC);
        m.insert(QStringLiteral("freqMhz"), c.freqMhz);
        m.insert(QStringLiteral("freqMaxMhz"), c.freqMaxMhz);
        out << m;
    }
    return out;
}
