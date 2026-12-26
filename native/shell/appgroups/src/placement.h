// SPDX-License-Identifier: AGPL-3.0-or-later
// Placement: which graphics cards an app may use (the gpu-compute grant) and an optional memory cap for its group. A
// person or agent sets it per app (`taos-appgroups placement`); an app that has no setting gets the card with the most
// video memory, and no memory cap. The settings live in <data>/placement.json, next to the app index.
#pragma once
#include "appgroups.h"
#include "manifest.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QList>
#include <QString>
#include <QStringList>

namespace TaosAppGroups {

struct AppPlacement {
    QStringList gpus; // PCI addresses "0000:01:00.0", one per chosen card; empty = automatic (the default card)
    QString memory;   // "12GiB", "4096MiB" or "none" (no cap even if the manifest names one); empty = the manifest's
};

// "0000:01:00.0" (lower case, four digit domain).
bool validPci(const QString &s);
// A positive whole number of MiB or GiB, as Incus's limits.memory takes it.
bool validMemoryLimit(const QString &s);
// Bytes for every form Incus takes as limits.memory ("8GiB", "16GB", "8589934592", "50%"); -1 when it cannot be read.
qint64 memoryBytes(const QString &limit);
// The same in whole MiB for --json: null for no limit, -1 for one that cannot be read.
QJsonValue memoryMibJson(const QString &limit);
// The Incus device name for a compute card: gpu-compute-0000-01-00-0.
QString computeDeviceName(const QString &pci);
bool isComputeDeviceName(const QString &name);

// nvidia-smi's bus id ("00000000:01:00.0") in the form Incus takes; empty when it is not a PCI address.
QString normalizePci(const QString &busId);

// Every graphics card on this machine (display or 3D class, any vendor: NVIDIA 0x10de, AMD 0x1002, Intel 0x8086,
// other), from sysfs (TAOS_APPGROUPS_PCI_DIR in tests). A gpu-compute placement accepts one of these; the host's
// driver decides whether the group gets the matching runtime (ROCm/oneAPI or CUDA).
QStringList computeCards();
// True when `pci` is an NVIDIA graphics card (vendor 0x10de, display or 3D class) on this machine.
bool isNvidiaCard(const QString &pci);
// One graphics card on this machine as a page or agent sees it: the PCI address placement takes, and what the driver
// says about it (uuid "GPU-..." as nvidia-smi and the controller's card list name it, name, memory). What the driver
// did not say is empty (memoryMiB -1), never guessed.
struct LocalCard {
    QString pci, uuid, name;
    qint64 memoryMiB = -1;
};
QList<LocalCard> localCards();
// [{pci, uuid, name, memory_mib}] for --json (memory_mib null when unknown).
QJsonArray localCardsJson();

// The card an app with no setting gets: the one with the most video memory (the driver's answer when it has one;
// TAOS_APPGROUPS_NVIDIA_SMI in tests). Without memory figures and with several cards nothing is guessed: the result
// is empty and `why` says so.
QString defaultComputeCard(QString *why);

AppPlacement placementOf(const QString &appId);
// Empty gpu/memory fields clear that field. Returns false with `err` on a write problem.
bool setPlacement(const QString &appId, const AppPlacement &p, QString *err);
bool clearPlacement(const QString &appId, QString *err);
QJsonObject allPlacements();   // {appId: {gpus, memory}}, only what is set

// Applies `--gpu` to `cards`: empty leaves them, {"auto"} clears them (the default card), else every address must be an
// Graphics card on this computer and the app must ask for gpu-compute. One bad card refuses the whole change.
Result chooseCards(const Manifest &m, const QStringList &gpus, QStringList *cards);

// The larger of two caps (a container has one limit for all its apps): "none", no cap, is the largest, and empty, nothing
// asked, is the smallest. Of two equal caps the first is returned, and one that cannot be read is never replaced by a number.
QString largerMemory(const QString &a, const QString &b);

} // namespace TaosAppGroups
