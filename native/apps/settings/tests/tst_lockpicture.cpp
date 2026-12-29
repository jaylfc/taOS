// SPDX-License-Identifier: AGPL-3.0-or-later
// Appearance > Lock screen: the same picture as the desktop, or the person's own. The real page, by keyboard.
#include <QAccessible>
#include <QFile>
#include <QQmlApplicationEngine>
#include <QtQml/qqml.h>

#include "apphost.h"
#include "rig.h"
#include "storeengine.h"
#include "testwallpapers.h"

using namespace Qt::StringLiterals;

class TstLockPicture : public QObject
{
    Q_OBJECT
    static QQuickItem *find(QQuickItem *root, const QString &name)
    {
        if (root->objectName() == name)
            return root;
        for (QQuickItem *c : root->childItems())
            if (QQuickItem *f = find(c, name))
                return f;
        return nullptr;
    }

private Q_SLOTS:
    void bothChoicesThroughThePage()
    {
        TestWallpapers wallpapers;
        qputenv("TAOS_WALLPAPER_DIR", wallpapers.path().toUtf8());
        Rig rig;
        Taos::Session session{Taos::ClientOptions()};
        Taos::registerQmlTypes();
        Taos::Store::registerStoreQmlTypes();
        Taos::AppContext context(&session, u"my.taos.settings"_s);
        context.setStyle(rig.ctx->style());
        QQmlApplicationEngine engine;
        context.setEngine(&engine);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        engine.load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!engine.rootObjects().isEmpty());
        auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
        QVERIFY(w);
        w->resize(1100, 900);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        QVERIFY(rig.ctx->nav()->navigate(u"appearance"_s, u"appearance.lockPicture"_s));
        ThemeManager *themes = rig.ctx->themes();
        QQuickItem *root = w->contentItem();
        auto item = [&](const QString &name) { return find(root, name); };
        auto visible = [&](const QString &name) { QQuickItem *i = item(name); return i && i->isVisible(); };
        auto press = [&](const QString &name, Qt::Key key) {
            QQuickItem *i = item(name);
            QVERIFY2(i, qPrintable(name));
            i->forceActiveFocus();
            QTest::keyClick(w, key);
        };

        QTRY_VERIFY(item(u"lock-picture"_s));
        QVERIFY(!themes->lockWallpaperOwn());
        QVERIFY(!visible(u"lock-tile-fjord"_s));                  // "Same" shows no second picker
        press(u"lock-picture"_s, Qt::Key_Right);                  // Own picture
        QTRY_VERIFY(themes->lockWallpaperOwn());
        QTRY_VERIFY(visible(u"lock-tile-fjord"_s));
        press(u"lock-tile-fjord"_s, Qt::Key_Return);
        QTRY_COMPARE(themes->lockWallpaperId(), u"fjord"_s);
        QTRY_VERIFY(item(u"lock-tile-fjord"_s));
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(item(u"lock-tile-fjord"_s));
        QVERIFY(a && a->state().checked);
        press(u"lock-name"_s, Qt::Key_Right);                     // Without the taOS name
        QTRY_COMPARE(themes->lockWallpaperId(), u"fjord-plain"_s);
        press(u"lock-name"_s, Qt::Key_Left);                      // and with it again
        QTRY_COMPARE(themes->lockWallpaperId(), u"fjord"_s);

        press(u"wallpaper-tile-dune"_s, Qt::Key_Return);          // the desktop changes, the lock picture stays
        QTRY_COMPARE(themes->wallpaperChoice(), u"dune"_s);
        QCOMPARE(themes->lockWallpaperId(), u"fjord"_s);
        QFile saved(rig.path(u"config/taos/appearance.json"_s));
        QVERIFY(saved.open(QIODevice::ReadOnly));
        QVERIFY(saved.readAll().contains("\"lockWallpaper\": \"fjord\""));

        press(u"lock-picture"_s, Qt::Key_Left);                   // Same as the desktop, at once
        QTRY_VERIFY(!themes->lockWallpaperOwn());
        QCOMPARE(themes->lockWallpaperId(), u"dune"_s);
        QTRY_VERIFY(!visible(u"lock-tile-fjord"_s));
        qunsetenv("TAOS_WALLPAPER_DIR");
    }
};

QTEST_MAIN(TstLockPicture)
#include "tst_lockpicture.moc"
