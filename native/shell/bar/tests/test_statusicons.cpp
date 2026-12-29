// SPDX-License-Identifier: AGPL-3.0-or-later
// The status icons over fake programs on a private bus: appear, menu, one action, gone, hostile data, locked.
#include <QtTest>
#include <QDBusArgument>
#include <QDBusMetaType>
#include <memory>

#include "fakebus.h"
#include "fakedbusmenu.h"
#include "tray/sniitem.h"
#include "tray/statusicons.h"
#include "tray/statusimages.h"

struct Pix { int w, h; QByteArray data; };
Q_DECLARE_METATYPE(Pix)
QDBusArgument &operator<<(QDBusArgument &a, const Pix &p) {
    a.beginStructure(); a << p.w << p.h << p.data; a.endStructure(); return a;
}
const QDBusArgument &operator>>(const QDBusArgument &a, Pix &p) {
    a.beginStructure(); a >> p.w >> p.h >> p.data; a.endStructure(); return a;
}

static QVariantMap props(const QString &id, const QList<Pix> &pixmaps, const QString &status = "Active") {
    return {{"Id", id}, {"Title", id + " title"}, {"Status", status}, {"IconName", QString()},
            {"IconPixmap", QVariant::fromValue(pixmaps)},
            {"Menu", QVariant::fromValue(QDBusObjectPath("/menu"))}, {"ItemIsMenu", false}};
}

class TestStatusIcons : public QObject {
    Q_OBJECT
    PrivateBus bus;
    std::unique_ptr<StatusIcons> icons;
    bool locked = false;
    int n = 0;

    struct Program {
        QString name;
        std::unique_ptr<FakeDBusMenuServer> server;
        QStringList activated;
    };
    std::unique_ptr<Program> program(const QVariantMap &p) {
        auto out = std::make_unique<Program>();
        out->name = QStringLiteral("prog-%1").arg(++n);
        QDBusConnection c = bus.connect(out->name);
        out->server = std::make_unique<FakeDBusMenuServer>(c);
        out->server->objs["/StatusNotifierItem"]["org.kde.StatusNotifierItem"] = p;
        out->server->addItem(0, 1, {{"label", "Sync _now"}});
        out->server->addItem(0, 2, {{"label", "Pause"}, {"enabled", false}});
        Program *raw = out.get();
        for (const char *m : {"Activate", "SecondaryActivate"})
            out->server->methods[QStringLiteral("org.kde.StatusNotifierItem.") + m] =
                [raw, m](const QDBusMessage &msg) { raw->activated << m; raw->server->reply(msg); };
        QDBusMessage r = QDBusMessage::createMethodCall("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                                                        "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem");
        r.setArguments({QStringLiteral("/StatusNotifierItem")});
        c.asyncCall(r);
        return out;
    }
    // The connection closes only when the last copy of it goes.
    void quit(Program &p) {
        p.server.reset();
        QDBusConnection::disconnectFromBus(p.name);
    }
    QVariantMap first() { return icons->items().value(0).toMap(); }

private slots:
    void initTestCase() {
        qDBusRegisterMetaType<Pix>();
        qDBusRegisterMetaType<QList<Pix>>();
        QVERIFY(bus.start());
    }
    void init() {
        locked = false;
        icons = std::make_unique<StatusIcons>(bus.connect(QStringLiteral("host-%1").arg(++n)));
        icons->setLockProbe([this] { return locked; });
        icons->setActive(true);
        QVERIFY(icons->active());
    }
    void cleanup() { icons->setActive(false); icons.reset(); }

    void anIconAppearsRunsOneActionAndGoesWithItsProgram() {
        auto p = program(props("sync", {{2, 2, QByteArray(16, char(255))}}));
        QTRY_COMPARE(icons->items().size(), 1);
        QCOMPARE(first().value("id").toString(), QStringLiteral("sync"));
        QCOMPARE(first().value("name").toString(), QStringLiteral("sync title"));
        QVERIFY(first().value("hasMenu").toBool());
        QCOMPARE(icons->icon("sync").size(), QSize(2, 2));
        icons->openMenu("sync");
        QTRY_COMPARE(icons->rows("sync").size(), 2);
        QVERIFY(!icons->press("sync", "m:2"));  // disabled
        QVERIFY(icons->press("sync", "m:1"));
        QTRY_COMPARE(p->server->eventCount(), 1);
        icons->activate("sync");
        icons->secondaryActivate("sync");
        QTRY_COMPARE(p->activated, QStringList({"Activate", "SecondaryActivate"}));
        QCOMPARE(p->server->eventCount(), 1);
        QSignalSpy gone(icons.get(), &StatusIcons::gone);
        quit(*p);
        QTRY_COMPARE(icons->items().size(), 0);
        QCOMPARE(gone.size(), 1);
        QVERIFY(!icons->press("sync", "m:1"));
    }
    void attentionAndOrder() {
        auto a = program(props("alpha", {}));
        QTRY_COMPARE(icons->items().size(), 1);
        auto b = program(props("beta", {}, "NeedsAttention"));
        QTRY_COMPARE(icons->items().size(), 2);
        QVERIFY(icons->items().at(1).toMap().value("attention").toBool());
        icons->setOrder({"beta"});
        QCOMPARE(first().value("id").toString(), QStringLiteral("beta"));
        quit(*a);
        quit(*b);
        QTRY_COMPARE(icons->items().size(), 0);
    }
    // A "-symbolic" icon is a shape: it takes the bar's text colour, light or dark. A coloured one stays.
    void symbolicIconsTakeTheTextColour() {
        QTemporaryDir folder;
        QImage red(8, 8, QImage::Format_ARGB32);
        red.fill(Qt::transparent);
        red.setPixelColor(4, 4, Qt::red);
        QVERIFY(red.save(folder.filePath("sync-symbolic.png")));
        QVERIFY(red.save(folder.filePath("logo.png")));
        QVariantMap p = props("shape", {});
        p["IconName"] = "sync-symbolic";
        p["IconThemePath"] = folder.path();
        auto a = program(p);
        QTRY_COMPARE(icons->items().size(), 1);
        QVERIFY(first().value("symbolic").toBool());
        StatusImages images(icons.get());
        QSize size;
        const auto at = [&](const QString &url) {
            const QImage image = images.requestImage(url, &size, {});
            const QPoint mid(image.width() / 2, image.height() / 2);
            return std::pair(image.pixelColor(mid), image.pixelColor(0, 0).alpha());
        };
        QCOMPARE(at("1/shape").first, QColor(Qt::red));
        QCOMPARE(at("tint-ff0000ff/1/shape").first, QColor(Qt::blue));
        QCOMPARE(at("tint-ff0000ff/1/shape").second, 0);
        quit(*a);
        p = props("colour", {});
        p["IconName"] = "logo";
        p["IconThemePath"] = folder.path();
        auto b = program(p);
        QTRY_COMPARE(first().value("id").toString(), QStringLiteral("colour"));
        QVERIFY(!first().value("symbolic").toBool());
        quit(*b);
    }
    void hostileDataIsCut() {
        QVariantMap p = props("<b>x</b>" + QString(4000, 'y'),
                              {{100000, 100000, QByteArray(8, 'a')}, {512, 512, QByteArray(512 * 512 * 4, 'a')},
                               {4, 4, QByteArray(3, 'a')}});
        p["Title"] = QString("<img src=/etc/passwd>\n") + QString(4000, 'z');
        p["IconName"] = "/etc/passwd";
        p["IconThemePath"] = "/etc";
        auto prog = program(p);
        QTRY_COMPARE(icons->items().size(), 1);
        const QString name = first().value("name").toString();
        QVERIFY(name.size() <= 64 && !name.contains('<') && !name.contains('\n'));
        QVERIFY(first().value("id").toString().size() <= 64);
        QVERIFY(icons->icon(first().value("id").toString()).isNull());
        std::vector<std::unique_ptr<Program>> flood;
        for (int i = 0; i < 40; ++i) flood.push_back(program(props(QStringLiteral("f%1").arg(i), {})));
        QTest::qWait(500);
        QVERIFY(icons->items().size() <= 32);
        quit(*prog);
        for (const auto &f : flood) quit(*f);
    }
    void lockedShowsAndRunsNothing() {
        auto p = program(props("sync", {}));
        QTRY_COMPARE(icons->items().size(), 1);
        icons->openMenu("sync");
        QTRY_COMPARE(icons->rows("sync").size(), 2);
        locked = true;
        icons->refresh();
        QCOMPARE(icons->items().size(), 0);
        QVERIFY(icons->rows("sync").isEmpty());
        QVERIFY(!icons->press("sync", "m:1"));
        QCOMPARE(p->server->eventCount(), 0);
        quit(*p);
    }
};

QTEST_MAIN(TestStatusIcons)
#include "test_statusicons.moc"
