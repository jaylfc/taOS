// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QObject>
#include <QProcess>
#include <QTimer>
#include <QVariantList>

// The graphics cards of this machine, with nothing hardcoded: every /sys/class/drm/cardN that is a PCI
// device, whatever the vendor and however many (none, an iGPU, AMD, NVIDIA or a mix).
// Live numbers where the platform gives them without opening a render node:
//   AMD     sysfs gpu_busy_percent, mem_info_vram_used/total
//   NVIDIA  `nvidia-smi --query-gpu` (one process at a time, only while active)
//   Intel   current/maximum frequency only; busy is unknown
// Unknown is -1 (shown as "Not available").
class Gpus : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList cards READ cards NOTIFY changed)
public:
    struct Card {
        QString pci;      // "0000:01:00.0"
        QString vendorId; // "0x10de"
        QString vendor;   // "NVIDIA", "AMD", "Intel", "Graphics"
        QString driver;
        QString name;
        bool display = false;   // drives a connected output
        double busy = -1, vramUsed = -1, vramTotal = -1, tempC = -1, freqMhz = -1, freqMaxMhz = -1;
    };
    explicit Gpus(QObject *parent = nullptr);
    void setActive(bool on);
    QVariantList cards() const;
    // Names the controller's worker report gives for this host, by PCI address (lower case).
    void setNames(const QHash<QString, QString> &byPci);

    static QString vendorName(const QString &vendorId);
    static QVector<Card> scan(const QString &drmRoot);
    // Parses `nvidia-smi --query-gpu=pci.bus_id,name,utilization.gpu,memory.used,memory.total,temperature.gpu
    // --format=csv,noheader,nounits` into the cards (matched by PCI address).
    static void applyNvidiaSmi(const QByteArray &csv, QVector<Card> *cards);
    static QString normalisePci(const QString &busId);   // "00000000:01:00.0" -> "0000:01:00.0"
public slots:
    void tick();
signals:
    void changed();
private:
    QString m_root;
    QTimer m_timer;
    QProcess m_smi;
    QVector<Card> m_cards;
    QHash<QString, QString> m_names;
    bool m_haveSmi = false;
};
