// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QString>
#include <QStringList>

namespace Taos::Store {

struct CatalogueFiles {
    QStringList flathub;
    QStringList debian;
};

QStringList defaultFlatpakRoots();
QStringList defaultDebianRoots();
CatalogueFiles findCatalogues(const QStringList &flatpakRoots, const QStringList &debianRoots);
QByteArray fingerprint(const CatalogueFiles &files);

} // namespace Taos::Store
