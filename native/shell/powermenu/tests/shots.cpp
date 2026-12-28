// SPDX-License-Identifier: AGPL-3.0-or-later
// Offscreen pictures of the menu for review: taos-power-menu-shots <out-dir>. 540x1200, dark and light; set
// QT_SCALE_FACTOR=2 for the phone's pixels. No bus and no command: the window only looks at a stand-in for the menu.
#include <QDir>
#include <QGuiApplication>
#include <QQuickView>
#include <QTimer>
#include <QtQml>

#include "glass.h"
#include "theme.h"
#include "thememanager.h"

class Still : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString armed MEMBER armed NOTIFY changed)
    Q_PROPERTY(QString running MEMBER running NOTIFY changed)
    Q_PROPERTY(QString failed MEMBER failed NOTIFY changed)
public:
    QString armed, running, failed;
    void set(const QString &a, const QString &r, const QString &f) { armed = a; running = r; failed = f; emit changed(); }
signals:
    void changed();
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    if (argc < 2) { fprintf(stderr, "usage: taos-power-menu-shots <out-dir>\n"); return 2; }
    const QDir out(QString::fromLocal8Bit(argv[1]));
    out.mkpath(QStringLiteral("."));
    Theme theme;
    Style style(&theme);
    Still power;
    qmlRegisterSingletonInstance("Taos.PowerMenu", 1, 0, "Style", &style);
    qmlRegisterSingletonInstance("Taos.PowerMenu", 1, 0, "Power", &power);
    QQmlEngine qml;
    QQuickView view(&qml, nullptr);
    view.setResizeMode(QQuickView::SizeRootObjectToView);
    view.resize(540, 1200);
    for (const QString &variant : { QStringLiteral("dark"), QStringLiteral("light") }) {
        ThemeManager::Options o;
        o.pinnedVariant = variant;
        o.pinnedTheme = QStringLiteral("graphite");
        o.watch = false;
        o.transitionMs = 0;
        ThemeManager themes(&theme, o);
        QString err;
        if (!themes.start(&err)) { fprintf(stderr, "theme: %s\n", qPrintable(err)); return 1; }
        view.setColor(variant == QLatin1String("dark") ? QColor(0x2b, 0x35, 0x44) : QColor(0xb9, 0xc6, 0xd6));   // stands in for the apps behind it
        if (view.source().isEmpty()) view.setSource(QUrl(QStringLiteral("qrc:/taos/powermenu/qml/PowerMenu.qml")));
        if (view.status() != QQuickView::Ready) return 1;
        view.show();
        const struct { const char *name, *armed, *running, *failed; } states[] = {
            { "open", "", "", "" }, { "asking", "reboot", "", "" }, { "running", "", "poweroff", "" }, { "failed", "", "", "reboot" } };
        for (const auto &s : states) {
            power.set(QString::fromLatin1(s.armed), QString::fromLatin1(s.running), QString::fromLatin1(s.failed));
            QEventLoop l;
            QTimer::singleShot(250, &l, &QEventLoop::quit);
            l.exec();
            const QString f = out.filePath(QStringLiteral("power-menu-%1-%2.png").arg(QLatin1String(s.name), variant));
            if (!view.grabWindow().save(f)) return 1;
            printf("%s\n", qPrintable(f));
        }
    }
    return 0;
}
#include "shots.moc"
