// SPDX-License-Identifier: AGPL-3.0-or-later
#include "cli.h"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <cstdio>

#include "boardstate.h"
#include "desktopview.h"
#include "widgetconfig.h"

namespace OverviewCli {

QString usage() {
    return QStringLiteral(
        "usage: taos-overview-desktop [run]                start the board (a session component)\n"
        "       taos-overview-desktop get                  print the desktop view: icons or overview\n"
        "       taos-overview-desktop set icons|overview   change it\n"
        "       taos-overview-desktop toggle               flip it and print the new view\n"
        "       taos-overview-desktop widgets list [--json]\n"
        "       taos-overview-desktop widgets show|hide <id>\n"
        "       taos-overview-desktop board [--json]       what the board shows, as text\n"
        "Keyboard: Meta+Alt+O toggles the view. The view is the \"mode\" key of ~/.config/taos/desktop.json.\n");
}

static int fail(const QString &msg, int code = 1) {
    fprintf(stderr, "taos-overview-desktop: %s\n", qPrintable(msg));
    return code;
}

static int board(bool json, const QString &runtimeDir) {
    QFile f(BoardState::filePath(runtimeDir));
    if (!f.open(QIODevice::ReadOnly)) return fail(QStringLiteral("no board yet: the overview desktop has not been shown in this session (try: toggle)"), 3);
    const QByteArray bytes = f.readAll();
    if (json) { fwrite(bytes.constData(), 1, size_t(bytes.size()), stdout); return 0; }
    const QJsonObject o = QJsonDocument::fromJson(bytes).object();
    printf("Overview desktop (%s)\n", o.value(QStringLiteral("visible")).toBool() ? "shown" : "hidden; figures from when it was last shown");
    for (const QJsonValue &v : o.value(QStringLiteral("widgets")).toArray()) {
        const QJsonObject w = v.toObject();
        printf("\n%s: %s\n", qPrintable(w.value(QStringLiteral("title")).toString()), qPrintable(w.value(QStringLiteral("summary")).toString()));
        for (const QJsonValue &r : w.value(QStringLiteral("rows")).toArray()) printf("  - %s\n", qPrintable(r.toString()));
    }
    return 0;
}

static int widgets(const QStringList &a) {
    const QString p = WidgetConfig::path();
    if (a.size() >= 2 && a.at(1) == QLatin1String("list")) {
        const QStringList shown = WidgetConfig::visible(p);
        const bool json = a.contains(QStringLiteral("--json"));
        QJsonArray arr;
        for (const QString &id : WidgetConfig::builtins()) {
            if (json) arr.append(QJsonObject{{QStringLiteral("id"), id}, {QStringLiteral("title"), WidgetConfig::title(id)}, {QStringLiteral("visible"), shown.contains(id)}});
            else printf("%-10s %-6s %s\n", qPrintable(id), shown.contains(id) ? "shown" : "hidden", qPrintable(WidgetConfig::title(id)));
        }
        if (json) printf("%s", QJsonDocument(arr).toJson(QJsonDocument::Compact).constData());
        if (json) printf("\n");
        return 0;
    }
    if (a.size() == 3 && (a.at(1) == QLatin1String("show") || a.at(1) == QLatin1String("hide"))) {
        QString err;
        if (!WidgetConfig::setVisible(p, a.at(2), a.at(1) == QLatin1String("show"), &err)) return fail(err, 2);
        return 0;
    }
    return fail(usage(), 2);
}

int run(const QStringList &args, const QString &runtimeDir) {
    if (args.isEmpty() || args.first() == QLatin1String("run")) return -1;
    const QString cmd = args.first();
    const QString path = DesktopViewFile::path();
    QString err;
    if (cmd == QLatin1String("get") && args.size() == 1) {
        printf("%s\n", qPrintable(DesktopViewFile::read(path)));
        return 0;
    }
    if (cmd == QLatin1String("set") && args.size() == 2) {
        if (!DesktopViewFile::write(path, args.at(1), &err)) return fail(err, 2);
        printf("%s\n", qPrintable(args.at(1)));
        return 0;
    }
    if (cmd == QLatin1String("toggle") && args.size() == 1) {
        const QString next = DesktopViewFile::other(DesktopViewFile::read(path));
        if (!DesktopViewFile::write(path, next, &err)) return fail(err);
        printf("%s\n", qPrintable(next));
        return 0;
    }
    if (cmd == QLatin1String("widgets")) return widgets(args);
    if (cmd == QLatin1String("board")) return board(args.contains(QStringLiteral("--json")), runtimeDir);
    if (cmd == QLatin1String("--help") || cmd == QLatin1String("-h") || cmd == QLatin1String("help")) {
        printf("%s", qPrintable(usage()));
        return 0;
    }
    return fail(usage(), 2);
}

}  // namespace OverviewCli
