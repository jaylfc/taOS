// SPDX-License-Identifier: AGPL-3.0-or-later
#include "readings.h"
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>
#include <dlfcn.h>

namespace saver {

namespace {

constexpr int EveryMs = 1000;
// A card that sleeps now and then is asked this seldom, or it would never sleep again.
constexpr double SleeperSeconds = 15;
// The kernel counts drives in sectors of this size, whatever the drive has.
constexpr quint64 Sector = 512;

// The few parts of nvml.h that are used; its functions and numbers are a stable interface.
using NvmlDevice = void *;
struct NvmlUtilization { unsigned int gpu, memory; };

QString cardName(QString name) {
    name = name.trimmed();
    for (const char *maker : {"NVIDIA ", "GeForce "})
        if (name.startsWith(QLatin1String(maker))) name.remove(0, int(qstrlen(maker)));
    return name;
}

QJsonObject share(const QString &id, const QString &kind, double value) {
    return {{"id", id}, {"kind", kind}, {"value", qBound(0.0, value, 1.0)}};
}

}

bool NvidiaLoad::open() {
    if (m_open || m_missing) return m_open;
    if (!m_library) m_library = dlopen("libnvidia-ml.so.1", RTLD_LAZY | RTLD_LOCAL);
    const auto init = m_library ? reinterpret_cast<int (*)()>(dlsym(m_library, "nvmlInit_v2")) : nullptr;
    m_missing = !init;
    // This start touches no card yet, only asking for one does. (With the flag "no attach" it finds no card at all.)
    return m_open = init && init() == 0;
}

void NvidiaLoad::close() {
    if (!m_open) return;
    if (const auto shutdown = reinterpret_cast<int (*)()>(dlsym(m_library, "nvmlShutdown"))) shutdown();
    m_open = false;
}

std::optional<int> NvidiaLoad::of(const QByteArray &pciAddress) {
    if (!open()) return {};
    const auto find = reinterpret_cast<int (*)(const char *, NvmlDevice *)>(dlsym(m_library, "nvmlDeviceGetHandleByPciBusId_v2"));
    const auto load = reinterpret_cast<int (*)(NvmlDevice, NvmlUtilization *)>(dlsym(m_library, "nvmlDeviceGetUtilizationRates"));
    NvmlDevice device = nullptr;
    NvmlUtilization now{};
    if (find && load && find(pciAddress.constData(), &device) == 0 && load(device, &now) == 0) return int(now.gpu);
    if (!m_told) qWarning("readings: the NVIDIA driver does not answer for %s", pciAddress.constData());
    m_told = true;
    close();   // the driver may have been reloaded: a new start next time
    return {};
}

Sampler::Sampler(const QString &root, Load nvidia, std::function<void()> letGo)
    : m_root(root.endsWith('/') ? root : root + '/'), m_nvidia(std::move(nvidia)), m_letGo(std::move(letGo)) {}

QByteArray Sampler::read(const QString &path) const {
    QFile file(m_root + path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
}

QJsonObject Sampler::processor() {
    double whole = -1;
    QMap<int, double> cores;   // by the first thread of the core
    for (const QByteArray &line : read("proc/stat").split('\n')) {
        if (!line.startsWith("cpu")) continue;
        const QList<QByteArray> part = line.simplified().split(' ');
        if (part.size() < 6) continue;
        // user nice system idle iowait irq softirq steal; guest time is in user already.
        Ticks now;
        for (int i = 1; i < qMin(9, int(part.size())); ++i) now.all += part[i].toULongLong();
        now.idle = part[4].toULongLong() + part[5].toULongLong();
        const bool known = m_ticks.contains(part[0]);
        const Ticks before = m_ticks.value(part[0]);
        m_ticks.insert(part[0], now);
        if (!known || now.all <= before.all) continue;
        // The wait counter can go back a little.
        const double idle = now.idle > before.idle ? double(now.idle - before.idle) : 0;
        const double busy = qBound(0.0, 1 - idle / double(now.all - before.all), 1.0);
        if (part[0] == "cpu") {
            whole = busy;
            continue;
        }
        const QString number = QString::fromLatin1(part[0].mid(3));
        if (!m_coreOf.contains(number))
            m_coreOf.insert(number, read("sys/devices/system/cpu/cpu" + number + "/topology/core_cpus_list").trimmed());
        // "0,8" or "0-1": the threads of one core. The busier one counts for it.
        QByteArray first = m_coreOf.value(number);
        first = first.split(',').first().split('-').first();
        const int core = first.isEmpty() ? number.toInt() : first.toInt();
        cores[core] = qMax(cores.value(core, 0), busy);
    }
    if (whole < 0) return {};
    QJsonObject orb = share("cpu", "cpu", whole);
    QJsonArray list;
    for (const double busy : std::as_const(cores)) list.append(busy);
    orb["cores"] = list;
    return orb;
}

QJsonObject Sampler::memory() const {
    double total = 0, free = -1;
    for (const QByteArray &line : read("proc/meminfo").split('\n')) {
        const QList<QByteArray> part = line.simplified().split(' ');
        if (part.size() < 2) continue;
        if (part[0] == "MemTotal:") total = part[1].toDouble();
        if (part[0] == "MemAvailable:") free = part[1].toDouble();
    }
    return total > 0 && free >= 0 ? share("ram", "ram", 1 - free / total) : QJsonObject();
}

QJsonArray Sampler::graphics(double seconds) {
    QJsonArray list;
    const auto add = [&list](const QString &address, double value, const QString &name) {
        // By its slot: a card without an answer does not hand its number to the next one.
        QJsonObject orb = share("gpu-" + address, "gpu", value);
        if (!name.isEmpty()) orb["name"] = name;
        list.append(orb);
    };
    const QString pci = "sys/bus/pci/devices/";
    const auto asleep = [this](const QString &power) { return read(power + "/runtime_status").trimmed() == "suspended"; };
    bool sleepers = false;
    const QDir nvidia(m_root + "proc/driver/nvidia/gpus");
    for (const QString &address : nvidia.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
        const QString power = pci + address + "/power";
        QString name;
        for (const QByteArray &line : read("proc/driver/nvidia/gpus/" + address + "/information").split('\n'))
            if (line.startsWith("Model:")) name = cardName(QString::fromUtf8(line.mid(6)));
        if (asleep(power)) {
            // Asking would wake it.
            sleepers = true;
            m_cards.remove(address);
            add(address, 0, name);
            continue;
        }
        const bool sleeper = read(power + "/runtime_suspended_time").trimmed().toULongLong() > 0;
        sleepers = sleepers || sleeper;
        Card &card = m_cards[address];
        if (!sleeper || seconds - card.askedAt >= SleeperSeconds) {
            card.askedAt = seconds;
            card.load = m_nvidia ? m_nvidia(address.toLatin1()) : std::nullopt;
        }
        if (card.load) add(address, *card.load / 100.0, name);
    }
    if (sleepers && m_letGo) m_letGo();
    // AMD: the driver writes it in a file.
    const QDir drm(m_root + "sys/class/drm");
    for (const QString &card : drm.entryList({"card*"}, QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
        if (card.contains('-')) continue;   // a monitor of the card
        const QString device = "sys/class/drm/" + card + "/device";
        if (!QFile::exists(m_root + device + "/gpu_busy_percent")) continue;
        const QString name = cardName(QString::fromUtf8(read(device + "/product_name")));
        if (asleep(device + "/power")) {
            add(card, 0, name);
            continue;
        }
        bool ok = false;
        const int load = read(device + "/gpu_busy_percent").trimmed().toInt(&ok);
        if (ok) add(card, load / 100.0, name);
    }
    return list;
}

std::optional<double> Sampler::moved(const QString &folder, QHash<QString, quint64> &before,
                                     const std::function<std::optional<quint64>(const QString &)> &count) const {
    QHash<QString, quint64> now;
    double sum = 0;
    bool compared = false;
    for (const QString &name : QDir(m_root + folder).entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        const QString path = folder + "/" + name;
        // Partitions, encrypted and compressed layers, bridges and tunnels have no device of their own; what goes
        // through them would count twice.
        if (!QFileInfo::exists(m_root + path + "/device")) continue;
        const std::optional<quint64> bytes = count(path);
        if (!bytes) continue;
        now.insert(name, *bytes);
        if (!before.contains(name)) continue;
        compared = true;
        const quint64 old = before.value(name);
        if (*bytes > old) sum += double(*bytes - old);
    }
    before = now;
    if (!compared) return {};
    return sum;
}

QByteArray Sampler::look(double seconds) {
    QJsonArray orbs;
    if (const QJsonObject orb = processor(); !orb.isEmpty()) orbs.append(orb);
    for (const QJsonValue &orb : graphics(seconds)) orbs.append(orb);
    if (const QJsonObject orb = memory(); !orb.isEmpty()) orbs.append(orb);

    const double passed = m_last < 0 ? 0 : seconds - m_last;
    m_last = seconds;
    const auto rate = [&orbs, passed](const char *kind, std::optional<double> bytes) {
        if (bytes && passed > 0) orbs.append(QJsonObject{{"id", kind}, {"kind", kind}, {"rate", *bytes / passed}});
    };
    rate("disk", moved("sys/block", m_drives, [this](const QString &path) -> std::optional<quint64> {
        const QList<QByteArray> part = read(path + "/stat").simplified().split(' ');
        if (part.size() < 7) return {};
        return (part[2].toULongLong() + part[6].toULongLong()) * Sector;
    }));
    rate("net", moved("sys/class/net", m_network, [this](const QString &path) -> std::optional<quint64> {
        const QByteArray in = read(path + "/statistics/rx_bytes"), out = read(path + "/statistics/tx_bytes");
        if (in.isEmpty() || out.isEmpty()) return {};
        return in.trimmed().toULongLong() + out.trimmed().toULongLong();
    }));
    const QJsonObject machine{{"id", "this"}, {"own", true}, {"orbs", orbs}};
    return QJsonDocument(QJsonObject{{"machines", QJsonArray{machine}}}).toJson(QJsonDocument::Compact);
}

Readings::Readings(QObject *parent) : QObject(parent) {}

Readings::~Readings() {
    m_thread.quit();
    // A driver that hangs must not hold up the end of the picture.
    if (!m_thread.wait(2000)) {
        m_thread.terminate();
        m_thread.wait(1000);
    }
}

void Readings::start() {
    if (m_thread.isRunning()) return;
    auto *timer = new QTimer;
    timer->setInterval(EveryMs);
    timer->moveToThread(&m_thread);
    auto nvidia = std::make_shared<NvidiaLoad>();
    auto sampler = std::make_shared<Sampler>(QStringLiteral("/"),
        [nvidia](const QByteArray &address) { return nvidia->of(address); }, [nvidia] { nvidia->close(); });
    auto clock = std::make_shared<QElapsedTimer>();
    clock->start();
    const auto look = [this, sampler, clock] { Q_EMIT measured(sampler->look(double(clock->nsecsElapsed()) / 1e9)); };
    connect(timer, &QTimer::timeout, timer, look);
    connect(&m_thread, &QThread::started, timer, [timer, look] { look(); timer->start(); });
    connect(&m_thread, &QThread::finished, timer, &QObject::deleteLater);
    m_thread.setObjectName(QStringLiteral("readings"));
    m_thread.start(QThread::LowestPriority);
}

} // namespace saver
