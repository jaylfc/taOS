// SPDX-License-Identifier: AGPL-3.0-or-later
#include "actions.h"

#include <QVariantMap>
#include <cstdio>

#include "applaunch.h"
#include "desktopentry.h"
#include "desktopview.h"

QuickActions::QuickActions(DesktopView *view, QObject *parent) : QObject(parent), m_view(view) {}

QVariantList QuickActions::actions() const {
    auto a = [](const char *id, const QString &label, const QString &hint) {
        return QVariantMap{{QStringLiteral("id"), QString::fromLatin1(id)}, {QStringLiteral("label"), label}, {QStringLiteral("hint"), hint}};
    };
    return {a("launcher", tr("Apps"), tr("Open the launcher")),
            a("activity", tr("Activity"), tr("Open Activity")),
            a("decisions", tr("Decisions"), tr("Open Decisions")),
            a("settings", tr("Settings"), tr("Open Settings")),
            a("lock", tr("Lock"), tr("Lock the screen"))};
}

bool QuickActions::launchEntry(const QString &id, const QStringList &extra) {
    DesktopIndex idx;
    idx.scan(Desktop::defaultDirs());
    const DesktopEntry *e = idx.byId(id);
    QString program;
    QStringList args;
    if (!e || !Desktop::commandLine(e->exec, &program, &args)) {
        fprintf(stderr, "taos-overview-desktop: %s is not installed\n", qPrintable(id));
        return false;
    }
    args << extra;
    QString err;
    if (!taos::launchApp(program, args, &err)) {
        fprintf(stderr, "taos-overview-desktop: cannot start %s: %s\n", qPrintable(id), qPrintable(err));
        return false;
    }
    return true;
}

bool QuickActions::run(const QString &id) {
    QString err;
    if (id == QLatin1String("launcher")) return taos::launchApp(QStringLiteral("taos-launcher"), {QStringLiteral("toggle")}, &err);
    if (id == QLatin1String("activity")) return launchEntry(QStringLiteral("my.taos.dashboard"));
    if (id == QLatin1String("decisions")) return launchEntry(QStringLiteral("my.taos.decisions"));
    if (id == QLatin1String("settings")) return launchEntry(QStringLiteral("my.taos.settings"));
    if (id == QLatin1String("lock")) return taos::launchApp(QStringLiteral("loginctl"), {QStringLiteral("lock-session")}, &err);
    // Not on the grid: the clock card's "Set location", and "icons" for the CLI and agents (the bar toggles).
    if (id == QLatin1String("weather")) return launchEntry(QStringLiteral("my.taos.settings"), {QStringLiteral("--search"), QStringLiteral("weather")});
    if (id == QLatin1String("icons")) return m_view && m_view->setMode(QStringLiteral("icons"));
    return false;
}
