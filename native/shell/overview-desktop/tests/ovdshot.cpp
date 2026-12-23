// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders the overview desktop offscreen with the fixture controller data, over the wallpaper, at a given
// output size and theme; writes a PNG. `--check` only loads the board and fails on any QML error or a
// missing widget (registered as the ovd-qml-loads test).
//   ovdshot --size 3840x1200 --theme graphite --variant dark --bar 40 --out shot.png
#include <QCommandLineParser>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTimer>
#include <cstdio>

#include "services.h"

// The fixtures are dated around epoch 1000000000; move them to "now" so ages read like a real morning.
static QVariant shift(const QVariant &v, double delta) {
    if (v.typeId() == QMetaType::QVariantMap) {
        QVariantMap m = v.toMap();
        for (auto it = m.begin(); it != m.end(); ++it) {
            if ((it.key() == u"timestamp" || it.key() == u"created_at" || it.key() == u"last_heartbeat") && it.value().toDouble() > 0)
                it.value() = it.value().toDouble() + delta;
            else it.value() = shift(it.value(), delta);
        }
        return m;
    }
    if (v.typeId() == QMetaType::QVariantList) {
        QVariantList l = v.toList();
        for (QVariant &x : l) x = shift(x, delta);
        return l;
    }
    return v;
}
static QVariant fx(const char *name) {
    QFile f(QStringLiteral(OVD_FIXTURES "/") + QLatin1String(name));
    const QVariant v = f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).toVariant() : QVariant();
    return shift(v, QDateTime::currentSecsSinceEpoch() - 1000000000.0 - 120);
}

// Delegates of a Repeater or a Loader are visual children, not always QObject children: walk the item tree.
static QQuickItem *findItem(QQuickItem *in, const QString &name) {
    if (!in) return nullptr;
    if (in->objectName() == name) return in;
    for (QQuickItem *c : in->childItems())
        if (QQuickItem *f = findItem(c, name)) return f;
    return nullptr;
}

int main(int argc, char **argv) {
    qputenv("TAOS_OVD_NVIDIA_SMI_FIXTURE", OVD_FIXTURES "/nvidia-smi.csv");   // never run nvidia-smi from a test
    QGuiApplication app(argc, argv);
    QCommandLineParser p;
    QCommandLineOption size(QStringLiteral("size"), QStringLiteral("WxH"), QStringLiteral("size"), QStringLiteral("1920x1080"));
    QCommandLineOption theme(QStringLiteral("theme"), QStringLiteral("theme id"), QStringLiteral("id"));
    QCommandLineOption variant(QStringLiteral("variant"), QStringLiteral("dark|light"), QStringLiteral("v"), QStringLiteral("dark"));
    QCommandLineOption bar(QStringLiteral("bar"), QStringLiteral("bar height"), QStringLiteral("px"), QStringLiteral("40"));
    QCommandLineOption out(QStringLiteral("out"), QStringLiteral("png"), QStringLiteral("file"));
    QCommandLineOption check(QStringLiteral("check"), QStringLiteral("load only"));
    QCommandLineOption reduce(QStringLiteral("reduce-motion"), QStringLiteral("no motion"));
    p.addOptions({size, theme, variant, bar, out, check, reduce});
    p.process(app);
    const QStringList wh = p.value(size).split('x');
    const QSize screen(wh.value(0).toInt(), wh.value(1).toInt());
    const int barH = p.value(bar).toInt();

    BoardServices::Options o;
    o.runtimeDir = QDir::tempPath() + QStringLiteral("/ovdshot-run");
    o.theme = p.value(theme);
    o.variant = p.value(variant);
    o.reduceMotion = p.isSet(reduce) || p.isSet(check);
    qputenv("TAOS_OVERVIEW_CONFIG", (o.runtimeDir + QStringLiteral("/overview.json")).toUtf8());
    BoardServices svc(o);
    QString err;
    if (!svc.startTheme(&err)) { fprintf(stderr, "ovdshot: theme: %s\n", qPrintable(err)); return 1; }
    svc.registerQml();
    svc.feed->adopt(fx("agents.json"), fx("workers.json"), fx("decisions.json"), fx("notifications.json"), fx("backup.json"),
                    QDateTime::currentSecsSinceEpoch());
    svc.local.setActive(true);
    svc.gpus.setActive(true);
    QFile pf(QStringLiteral(OVD_FIXTURES "/incus-storage.json"));
    if (pf.open(QIODevice::ReadOnly)) svc.pools.adopt(pf.readAll());

    QQuickView view;
    view.setColor(QColor(QStringLiteral("black")));
    view.resize(screen);
    view.setResizeMode(QQuickView::SizeRootObjectToView);
    // The wallpaper behind (as the wallpaper layer draws it) and the board below the bar's reserved band.
    QByteArray qml = "import QtQuick\nimport Taos.OverviewDesktop\nItem {\n"
                     " Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; source: Wallpaper.source; sourceSize: Qt.size(width, height) }\n"
                     " Rectangle { width: parent.width; height: BAR; color: Style.ground; opacity: 0.7 }\n"
                     " Loader { y: BAR; width: parent.width; height: parent.height - BAR; source: \"qrc:/taos/overview-desktop/qml/Board.qml\";\n"
                     "   onLoaded: item.screenSize = Qt.size(SW, SH) }\n}\n";
    qml.replace("BAR", QByteArray::number(barH)).replace("SW", QByteArray::number(screen.width())).replace("SH", QByteArray::number(screen.height()));
    int failures = 0;
    QObject::connect(view.engine(), &QQmlEngine::warnings, [&](const QList<QQmlError> &w) {
        for (const auto &e : w) { fprintf(stderr, "ovdshot: qml: %s\n", qPrintable(e.toString())); ++failures; }
    });
    QQmlComponent comp(view.engine());
    comp.setData(qml, QUrl(QStringLiteral("qrc:/ovdshot.qml")));
    QObject *root = comp.create();
    if (!root) {
        for (const auto &e : comp.errors()) fprintf(stderr, "ovdshot: %s\n", qPrintable(e.toString()));
        return 1;
    }
    view.setContent(QUrl(), &comp, root);
    view.show();
    QTimer::singleShot(p.isSet(check) ? 800 : 2500, &app, [&] {
        for (const QString &id : WidgetConfig::builtins())
            if (!findItem(qobject_cast<QQuickItem *>(root), QStringLiteral("widget-") + id)) { fprintf(stderr, "ovdshot: widget %s missing\n", qPrintable(id)); ++failures; }
        if (!p.isSet(check) && p.isSet(out)) {
            const QImage img = view.grabWindow();
            if (img.isNull() || !img.save(p.value(out))) { fprintf(stderr, "ovdshot: cannot save %s\n", qPrintable(p.value(out))); ++failures; }
            else printf("ovdshot: wrote %s (%dx%d)\n", qPrintable(p.value(out)), img.width(), img.height());
        }
        app.exit(failures ? 1 : 0);
    });
    return app.exec();
}
