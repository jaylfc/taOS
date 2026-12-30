// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Dock: the one button that hands over to the dock's own Customise screen.
#include <QJsonDocument>
#include <QLocalServer>
#include <QLocalSocket>
#include <QtTest>

#include "rig.h"

using namespace TaosSettings;

class TestDockPage : public QObject {
    Q_OBJECT
private slots:
    // The one button that hands over to the dock's own Customise screen.
    void dockCustomiseAsksTheRunningDock() {
        Rig r;
        QTemporaryDir run;
        qputenv("XDG_RUNTIME_DIR", run.path().toUtf8());
        DockSettings *d = r.ctx->dock();
        bool heardNobody = true;
        QVERIFY(QMetaObject::invokeMethod(d, "customise", Q_RETURN_ARG(bool, heardNobody)));
        QVERIFY(!heardNobody);                       // no dock running: said, not silently dropped
        QDir().mkpath(run.path() + "/taos-shell");
        QLocalServer server;
        QVERIFY(server.listen(run.path() + "/taos-shell/dock.sock"));
        QStringList heard;
        connect(&server, &QLocalServer::newConnection, this, [&] {
            while (QLocalSocket *s = server.nextPendingConnection())
                connect(s, &QLocalSocket::readyRead, this, [&heard, s] { heard << QString::fromUtf8(s->readAll()).trimmed(); });
        });
        bool ok = false;
        QVERIFY(QMetaObject::invokeMethod(d, "customise", Q_RETURN_ARG(bool, ok)));
        QVERIFY(ok);
        QTRY_VERIFY(heard.contains("customise"));
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QStringList ids;
        for (const QVariant &v : c->search("sections")) ids << v.toMap()["id"].toString();
        QVERIFY(ids.contains("dock.sections"));
    }
    void minimiseIntoIconIsWrittenForTheDock() {
        Rig r;
        DockSettings *d = r.ctx->dock();
        QCOMPARE(d->minimiseIntoIcon(), false);
        QVERIFY(d->set("minimiseIntoIcon", true));
        QCOMPARE(d->minimiseIntoIcon(), true);
        QFile f(r.path("config/taos/dock.json"));
        QVERIFY(f.open(QIODevice::ReadOnly));
        QCOMPARE(QJsonDocument::fromJson(f.readAll()).object().value("minimiseIntoIcon"), QJsonValue(true));
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QStringList ids;
        for (const QVariant &v : c->search("minimise")) ids << v.toMap()["id"].toString();
        QVERIFY(ids.contains("dock.minimiseIntoIcon"));
    }
    void dockPreviewPicturesIsListed() {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QCOMPARE(c->sectionOf(QStringLiteral("dock.previewPictures")), QStringLiteral("dock"));
        QCOMPARE(c->title(QStringLiteral("dock.previewPictures")), QStringLiteral("Live pictures of the windows"));
        QCOMPARE(c->description(QStringLiteral("dock.previewPictures")),
                 QStringLiteral("Off: the previews show the app's icon and the window titles. "
                                "The dock never reads the screen then."));
    }
};

QTEST_MAIN(TestDockPage)
#include "tst_dockpage.moc"
