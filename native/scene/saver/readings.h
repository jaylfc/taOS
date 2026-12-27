// SPDX-License-Identifier: AGPL-3.0-or-later
// What this PC measures of itself, for the beams of the picture: processor, memory, graphics cards, drives and
// network. Read from the kernel once a second in a thread of its own, without a helper program and without the hub.
// It holds nobody's data, so it goes on while the desktop is locked. What cannot be read is left out, never made up.
#pragma once
#include <QByteArray>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QThread>
#include <functional>
#include <memory>
#include <optional>

namespace saver {

// The load of NVIDIA cards, 0 to 100, from the library that comes with their driver (NVML), opened only when needed.
class NvidiaLoad {
public:
    NvidiaLoad() = default;
    ~NvidiaLoad() { close(); }
    Q_DISABLE_COPY_MOVE(NvidiaLoad)
    std::optional<int> of(const QByteArray &pciAddress);
    void close();    // lets go of the cards, so that they can sleep

private:
    bool open();
    void *m_library = nullptr;
    bool m_open = false, m_missing = false, m_told = false;
};

// One look at the machine. `root` stands in for "/" in tests, `nvidia` for the driver's library.
class Sampler {
public:
    using Load = std::function<std::optional<int>(const QByteArray &)>;
    explicit Sampler(const QString &root = QStringLiteral("/"), Load nvidia = {}, std::function<void()> letGo = {});
    // `seconds`: a clock that only goes forward. The JSON of shared/scene/core/flow.mjs. Processor, drives and
    // network need two looks, so the first one has none of them.
    QByteArray look(double seconds);

private:
    struct Ticks { quint64 all = 0, idle = 0; };
    QByteArray read(const QString &path) const;
    QJsonObject processor();
    QJsonObject memory() const;
    QJsonArray graphics(double seconds);
    // Bytes since the look before, over all devices with hardware behind them; nothing on the first look.
    std::optional<double> moved(const QString &folder, QHash<QString, quint64> &before,
                                const std::function<std::optional<quint64>(const QString &)> &count) const;

    const QString m_root;
    Load m_nvidia;
    std::function<void()> m_letGo;
    QHash<QByteArray, Ticks> m_ticks;
    QHash<QString, QByteArray> m_coreOf;
    QHash<QString, quint64> m_drives, m_network;
    struct Card { double askedAt = -1e9; std::optional<int> load; };
    QHash<QString, Card> m_cards;
    double m_last = -1;
};

class Readings : public QObject {
    Q_OBJECT
public:
    explicit Readings(QObject *parent = nullptr);
    ~Readings() override;
    void start();

Q_SIGNALS:
    void measured(const QByteArray &json);

private:
    QThread m_thread;
};

} // namespace saver
