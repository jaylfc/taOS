// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Graphics cards & memory for an app in an app group on this computer: the rules that bind the page to taos-appgroups
// (native/shell/appgroups, `placement get|set|clear`). The CLI takes cards by PCI address and one memory limit per app
// (the group holds the largest of its apps); the controller's card list names cards by uuid. The two meet through
// `placement get --json`, which lists this computer's NVIDIA cards with the uuid their driver gives them. A card the
// controller lists but this computer cannot hand to an app (another machine's, or not NVIDIA) is "not available":
// never matched by index or name.
#include <QHash>
#include <QJsonObject>
#include <QString>
#include <QStringList>

#include "gpuplacement.h"

namespace TaosSettings::GpuPlacement {

// uuid -> PCI address, from `placement get --json` ({cards: [{pci, uuid, ...}]}). Cards without a uuid are left out.
QHash<QString, QString> parseLocalCards(const QJsonObject &doc);
// "8GiB" -> 8192, "4096MiB" -> 4096; anything else (none, empty) -> -1.
int memoryLimitMib(const QString &limit);
// What an app gets with no setting of its own, in MiB (-1: no limit): its manifest's ask (`list`, memory_limit), else its
// group's default (`groups`, default_memory).
int defaultRamMib(const QString &manifestLimit, const QString &groupDefault);
// One app's stored setting ({gpus: [pci], memory}) as a Choice with its cards named by uuid. A PCI address no local
// card answers to is kept as it is (shown as a card that is not connected).
Choice parseGroupAppPlacement(const QJsonObject &o, const QHash<QString, QString> &pciByUuid);
// placement set <app-id> [--gpu auto | --gpu <pci> ...] --memory default|none|<n>MiB --json. withCards false (the app does not
// ask for the gpu-compute grant): no --gpu. A chosen card with no PCI address here goes to *missing and the result is
// empty: nothing may be sent.
QStringList groupAppArgs(const QString &appId, const Choice &c, bool withCards, const QHash<QString, QString> &pciByUuid,
                         QStringList *missing);
// placement clear <app-id> --json: back to the automatic card and no limit of its own.
QStringList groupAppResetArgs(const QString &appId);
// The plain sentence for an app in an app group (effectSentence calls it for kGroupApp).
QString groupAppEffect(const QString &name, const Choice &c, const Devices &d);
// The sentence for an app whose card this computer cannot name (its driver listed no card): never a guess.
QString unknownCardEffect(const QString &name, int ramLimitMib);
// The sentence for an app that does not ask for a CUDA card: only its memory limit can be set.
QString memoryOnlyEffect(const QString &name, int ramLimitMib);

} // namespace TaosSettings::GpuPlacement
