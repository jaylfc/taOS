// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QMap>
#include <QStringView>

namespace Taos::ProjectsApp::Activity {

/// Map every activity kind the controller logs to a plain human-readable word.
/// Unknown kinds fall back to turning dots into spaces (e.g. "foo.bar" -> "foo bar"),
/// never returning raw data or ids.
QString kindToWord(QStringView kind);

/// One event as a plain sentence: "Neon closed Fix the login page", or "Neon closed a card" when the title is not
/// known. A kind without a sentence of its own reads with its label (kindToWord).
QString sentence(const QString &name, QStringView kind, const QString &title);

/// The complete kind->word table, one entry per kind the controller logs today.
const QMap<QString, QString>& kindMap();

} // namespace Taos::ProjectsApp::Activity
