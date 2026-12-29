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
