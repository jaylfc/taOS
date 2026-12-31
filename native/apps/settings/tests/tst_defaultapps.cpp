// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Default apps: what the page says opens a file is what opens it, and a choice changes only its own lines.
#include <QFile>
#include <QQmlApplicationEngine>
#include <QQuickWindow>
#include <QSignalSpy>
#include <QtQml/qqml.h>
#include <QtTest>
#include <unistd.h>

#include "apphost.h"
#include "defaultapps.h"
#include "mimeapps.h"
#include "rig.h"
#include "storeengine.h"

using namespace TaosSettings;
using namespace Qt::StringLiterals;

namespace {
QByteArray readAll(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray("(cannot be read)");
}
void put(const QString &path, const QByteArray &text)
{
    QDir().mkpath(QFileInfo(path).path());
    QFile f(path);
    QVERIFY2(f.open(QIODevice::WriteOnly | QIODevice::Truncate), qPrintable(path));
    QCOMPARE(f.write(text), text.size());
}
}  // namespace

// A person's folders and a system's application folder, both empty.
struct Home {
    QTemporaryDir dir;
    QByteArray cache = "[MIME Cache]\n";
    Home()
    {
        Rig::isolateEnvironment(dir.path());
        qputenv("XDG_DATA_DIRS", path("flathub").toUtf8());
        qputenv("XDG_CONFIG_DIRS", path("etc").toUtf8());
        qputenv("XDG_CURRENT_DESKTOP", "taOS:KDE");
    }
    QString path(const char *rel) const { return dir.path() + u'/' + QString::fromUtf8(rel); }
    QString mine() const { return path("config/mimeapps.list"); }
    // An installed app, as a package manager leaves it: the entry and its types in the folder's cache.
    void app(const QByteArray &id, const QByteArray &name, const QByteArray &types, const QByteArray &more = {})
    {
        put(path("flathub/applications/") + QString::fromUtf8(id) + u".desktop"_s,
            "[Desktop Entry]\nType=Application\nName=" + name + "\nExec=" + id + "\nMimeType=" + types + "\n" + more);
        for (const QByteArray &t : types.split(';'))
            if (!t.isEmpty())
                cache += t + '=' + id + ".desktop;\n";
        put(path("flathub/applications/mimeinfo.cache"), cache);
    }
};

class TestDefaultApps : public QObject {
    Q_OBJECT
    static QVariantMap row(const DefaultApps &a, const QString &id)
    {
        for (const QVariant &v : a.rows())
            if (v.toMap()[u"id"_s] == id)
                return v.toMap();
        return {};
    }
    static QString now(const DefaultApps &a, const QString &id) { return row(a, id)[u"currentName"_s].toString(); }
    static QStringList offered(const DefaultApps &a, const QString &id)
    {
        QStringList out;
        for (const QVariant &v : row(a, id)[u"choices"_s].toList())
            out << v.toMap()[u"name"_s].toString();
        return out;
    }

private Q_SLOTS:
    void theRowsAndTheirWords()
    {
        Home h;
        DefaultApps a(false);
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QStringList titles;
        for (const QVariant &v : a.rows())
            titles << c->title(u"defaultapps."_s + v.toMap()[u"id"_s].toString());
        QCOMPARE(titles, QStringList({u"Web browser"_s, u"Mail"_s, u"Folders"_s, u"Text files"_s, u"Pictures"_s, u"PDF files"_s,
                                      u"Videos"_s, u"Music"_s}));
        for (const QString &word : {u"open with"_s, u"browser"_s, u"viewer"_s, u"pdf"_s}) {
            bool found = false;
            for (const QVariant &v : c->search(word))
                found = found || v.toMap()[u"section"_s] == u"defaultapps"_s || v.toMap()[u"id"_s].toString().startsWith(u"defaultapps"_s);
            QVERIFY2(found, qPrintable(word));
        }
    }
    void anAppThatOpensTheTypeIsNamedWithoutAnyChoice()
    {
        Home h;
        h.app("viewer", "Viewer", "image/png;image/jpeg;");
        DefaultApps a(false);
        QCOMPARE(now(a, u"pictures"_s), u"Viewer"_s);
        QCOMPARE(row(a, u"pictures"_s)[u"mixed"_s], QVariant(false));
        QCOMPARE(now(a, u"pdf"_s), QString());
        QCOMPARE(offered(a, u"pdf"_s), QStringList());
        QVERIFY(!QFileInfo::exists(h.mine()));      // looking writes nothing
        QVERIFY(!QFileInfo::exists(h.path("etc")));
    }
    void offeredAreShownAppsThatNameTheTypeThemselves()
    {
        Home h;
        h.app("b", "beta", "image/png;");
        h.app("a", "Alpha", "image/png;");
        h.app("hid", "Hidden", "image/png;", "Hidden=true\n");
        h.app("nod", "NoDisplay", "image/png;", "NoDisplay=true\n");
        h.app("edit", "Editor", "text/plain;");
        put(h.mine(), "[Added Associations]\nimage/png=edit.desktop;\n[Default Applications]\nimage/png=gone.desktop;a.desktop;\n");
        DefaultApps a(false);
        QCOMPARE(offered(a, u"pictures"_s), QStringList({u"Alpha"_s, u"beta"_s}));
        QVERIFY(!now(a, u"pictures"_s).isEmpty());                       // the named default is gone, another one opens it
        QCOMPARE(now(a, u"pictures"_s), MimeApps::forExactType(u"image/png"_s).first().name);
    }
    void aTypeThatNothingOpensIsNoOtherApp()
    {
        Home h;
        put(h.path("flathub/applications/a.desktop"), "[Desktop Entry]\nType=Application\nName=A\nExec=a\nMimeType=image/png;image/jpeg;\n");
        put(h.mine(), "[Default Applications]\nimage/png=a.desktop\n");   // no cache: nothing is known to open image/jpeg
        DefaultApps a(false);
        QCOMPARE(now(a, u"pictures"_s), u"A"_s);
        QCOMPARE(row(a, u"pictures"_s)[u"mixed"_s], QVariant(false));
    }
    void differentAppsAndOneChoiceForAll()
    {
        Home h;
        h.app("a", "A", "image/png;image/jpeg;");
        h.app("b", "B", "image/png;image/jpeg;image/avif;");
        put(h.mine(), "[Default Applications]\nimage/png=a.desktop\nimage/jpeg=b.desktop\nimage/avif=b.desktop\n");
        DefaultApps a(false);
        QCOMPARE(row(a, u"pictures"_s)[u"mixed"_s], QVariant(true));
        QVERIFY(a.choose(u"pictures"_s, u"a.desktop"_s));
        QCOMPARE(row(a, u"pictures"_s)[u"mixed"_s], QVariant(false));    // avif is none of A's types
        QCOMPARE(readAll(h.mine()), QByteArray("[Default Applications]\nimage/png=a.desktop;\nimage/jpeg=a.desktop;b.desktop;\n"
                                               "image/avif=b.desktop\n"));
    }
    void onlyTheOwnLinesChange_data()
    {
        QTest::addColumn<QByteArray>("before");
        QTest::addColumn<QByteArray>("after");
        const QByteArray fresh = "[Default Applications]\nt/x=new.desktop;\n";
        QTest::newRow("no file") << QByteArray() << fresh;
        QTest::newRow("windows line ends, a comment, other sections, bytes that are no UTF-8")
            << QByteArray("# caf\xe9\r\n[Added Associations]\r\nt/x=old.desktop;\r\n\r\n[Default Applications]\r\n#t/x=no\r\nt/x = old.desktop\r\nt/xy=z.desktop\r\n\r\n[Other]\r\nt/x=1\r\n")
            << QByteArray("# caf\xe9\r\n[Added Associations]\r\nt/x=old.desktop;\r\n\r\n[Default Applications]\r\n#t/x=no\r\nt/x=new.desktop;old.desktop;\r\nt/xy=z.desktop\r\n\r\n[Other]\r\nt/x=1\r\n");
        QTest::newRow("a new line stands with its section") << QByteArray("[Default Applications]\na/b=c.desktop\n\n[Other]\nk=v\n")
                                                            << QByteArray("[Default Applications]\na/b=c.desktop\nt/x=new.desktop;\n\n[Other]\nk=v\n");
        QTest::newRow("no line end at the end") << QByteArray("[Default Applications]\nt/x=new.desktop;old.desktop")
                                                << QByteArray("[Default Applications]\nt/x=new.desktop;old.desktop;");
        QTest::newRow("no section, no line end") << QByteArray("[Other]\nk=v")
                                                 << QByteArray("[Other]\nk=v\n\n[Default Applications]\nt/x=new.desktop;");
        QTest::newRow("twice in the list, two lines")
            << QByteArray("[Default Applications]\nt/x=a.desktop;new.desktop;a.desktop\nq/q=r\nt/x=b.desktop;\n")
            << QByteArray("[Default Applications]\nt/x=new.desktop;a.desktop;b.desktop;\nq/q=r\n");
        QTest::newRow("removed before") << QByteArray("[Removed Associations]\nt/x=new.desktop;\nq/q=new.desktop;\n[Default Applications]\nt/x=a.desktop;\n")
                                        << QByteArray("[Removed Associations]\nq/q=new.desktop;\n[Default Applications]\nt/x=new.desktop;a.desktop;\n");
        QTest::newRow("removed with another one") << QByteArray("[Default Applications]\n[Removed Associations]\nt/x=new.desktop;o.desktop;\n")
                                                  << QByteArray("[Default Applications]\nt/x=new.desktop;\n[Removed Associations]\nt/x=o.desktop;\n");
    }
    void onlyTheOwnLinesChange()
    {
        QFETCH(QByteArray, before);
        QFETCH(QByteArray, after);
        QCOMPARE(DefaultApps::withDefault(before, {"t/x"}, "new.desktop", false), after);
        QCOMPARE(DefaultApps::withDefault(after, {"t/x"}, "new.desktop", false), after);
        if (!before.contains("t/x"))
            QCOMPARE(DefaultApps::withDefault(before, {"t/x"}, "new.desktop", true), before);
    }
    void theDesktopsOwnListFollowsTheChoice()
    {
        Home h;
        h.app("a", "A", "application/pdf;");
        h.app("b", "B", "application/pdf;");
        const QString own = h.path("config/taos-mimeapps.list");
        put(own, "[Default Applications]\napplication/pdf=b.desktop\nq/q=b.desktop\n");
        DefaultApps a(false);
        QCOMPARE(now(a, u"pdf"_s), u"B"_s);
        QVERIFY(a.choose(u"pdf"_s, u"a.desktop"_s));
        QCOMPARE(now(a, u"pdf"_s), u"A"_s);
        QCOMPARE(readAll(own), QByteArray("[Default Applications]\napplication/pdf=a.desktop;b.desktop;\nq/q=b.desktop\n"));
        QCOMPARE(readAll(h.mine()), QByteArray("[Default Applications]\napplication/pdf=a.desktop;\n"));
    }
    void aLinkStaysALink()
    {
        Home h;
        h.app("a", "A", "application/pdf;");
        QDir().mkpath(h.path("config"));
        QVERIFY(QFile::link(u"../dotfiles/apps"_s, h.mine()));           // nothing there yet
        DefaultApps a(false);
        QVERIFY(a.choose(u"pdf"_s, u"a.desktop"_s));
        QVERIFY(QFileInfo(h.mine()).isSymLink());
        QCOMPARE(readAll(h.path("dotfiles/apps")), QByteArray("[Default Applications]\napplication/pdf=a.desktop;\n"));
    }
    void aRefusedWriteIsSaidAndLosesNothing()
    {
        if (geteuid() == 0)
            QSKIP("root may write anywhere");
        Home h;
        h.app("a", "A", "application/pdf;");
        h.app("b", "B", "application/pdf;");
        put(h.mine(), "[Default Applications]\napplication/pdf=b.desktop;\n");
        QFile::setPermissions(h.path("config"), QFileDevice::ReadOwner | QFileDevice::ExeOwner);
        DefaultApps a(false);
        const bool saved = a.choose(u"pdf"_s, u"a.desktop"_s);
        QFile::setPermissions(h.path("config"), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        QVERIFY(!saved);
        QVERIFY(a.errorText().contains(h.mine()));
        QCOMPARE(now(a, u"pdf"_s), u"B"_s);
        QCOMPARE(readAll(h.mine()), QByteArray("[Default Applications]\napplication/pdf=b.desktop;\n"));
        QVERIFY(a.choose(u"pdf"_s, u"a.desktop"_s));
        QCOMPARE(a.errorText(), QString());
        QVERIFY(!a.choose(u"pdf"_s, u"gone.desktop"_s));
        QVERIFY(!a.errorText().isEmpty());
    }
    void anInstalledAppAndAnOutsideChangeShow()
    {
        Home h;
        DefaultApps a;
        QCOMPARE(now(a, u"pdf"_s), QString());
        h.app("a", "A", "application/pdf;");                             // its folder did not exist before
        QTRY_COMPARE(now(a, u"pdf"_s), u"A"_s);
        h.app("b", "B", "application/pdf;");
        QTRY_COMPARE(offered(a, u"pdf"_s).size(), 2);
        put(h.mine(), "[Default Applications]\napplication/pdf=b.desktop\n");
        QTRY_COMPARE(now(a, u"pdf"_s), u"B"_s);
        QVERIFY(a.choose(u"pdf"_s, u"a.desktop"_s));                     // the file is replaced: still followed
        QTest::qWait(500);
        put(h.mine(), "[Default Applications]\napplication/pdf=b.desktop\n");
        QTRY_COMPARE(now(a, u"pdf"_s), u"B"_s);
    }
    void thePage()
    {
        Rig rig;
        qputenv("XDG_DATA_DIRS", rig.path("flathub").toUtf8());
        qputenv("XDG_CONFIG_DIRS", rig.path("etc").toUtf8());
        const auto app = [&](const char *id, const char *name, const char *types) {
            put(rig.path("flathub/applications/") + QLatin1String(id), QByteArray("[Desktop Entry]\nType=Application\nName=") + name
                                                                           + "\nExec=x\nMimeType=" + types + "\n");
        };
        app("a.desktop", "Alpha", "image/png;image/jpeg;");
        app("b.desktop", "Beta", "image/png;image/jpeg;");
        put(rig.path("config/mimeapps.list"), "[Default Applications]\nimage/png=a.desktop\nimage/jpeg=b.desktop\n");
        put(rig.path("bin/taos-store"), "#!/bin/sh\ntouch " + rig.path("store-opened").toUtf8() + "\n");
        QFile::setPermissions(rig.path("bin/taos-store"), QFileDevice::ReadOwner | QFileDevice::ExeOwner);
        const QByteArray path = qgetenv("PATH");
        qputenv("PATH", rig.path("bin").toUtf8() + ':' + path);
        rig.ctx->defaults()->reload();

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
        QVERIFY(rig.ctx->nav()->navigate(u"defaultapps"_s));
        const std::function<QQuickItem *(QQuickItem *, const QString &)> find = [&](QQuickItem *in, const QString &name) -> QQuickItem * {
            if (in->objectName() == name)
                return in;
            for (QQuickItem *c : in->childItems())
                if (QQuickItem *f = find(c, name))
                    return f;
            return nullptr;
        };
        const auto item = [&](const QString &name) { return find(w->contentItem(), name); };
        QTRY_VERIFY(item(u"default-pictures"_s));
        QQuickItem *pick = item(u"default-pictures"_s);
        QCOMPARE(pick->property("displayText").toString(), u"Alpha"_s);
        QVERIFY(!item(u"default-store-pictures"_s)->isVisible());
        QVERIFY(!item(u"default-pdf"_s)->isVisible());

        pick->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);
        QTRY_VERIFY(readAll(rig.path("config/mimeapps.list")).contains("image/png=b.desktop;a.desktop;\nimage/jpeg=b.desktop;"));
        QTRY_COMPARE(pick->property("displayText").toString(), u"Beta"_s);
        QCOMPARE(item(u"default-pictures"_s), pick);                     // the row was not made anew,
        QVERIFY(pick->hasActiveFocus());                                  // so the keyboard stays on it
        QFile::setPermissions(rig.path("config"), QFileDevice::ReadOwner | QFileDevice::ExeOwner);
        QTest::keyClick(w, Qt::Key_Up);
        QTRY_VERIFY(!rig.ctx->defaults()->errorText().isEmpty() || geteuid() == 0);
        QFile::setPermissions(rig.path("config"), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        if (geteuid() != 0)
            QTRY_COMPARE(pick->property("displayText").toString(), u"Beta"_s);   // not saved: the old one is shown again

        QQuickItem *store = item(u"default-store-pdf"_s);
        QVERIFY(store && store->isVisible());
        store->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Space);
        QTRY_VERIFY(QFileInfo::exists(rig.path("store-opened")));
        qputenv("PATH", path);

        w->resize(360, 780);                                             // a narrow window: nothing sticks out
        w->setProperty("inDetail", true);
        for (const QString &name : {u"default-pictures"_s, u"default-store-pdf"_s}) {
            QQuickItem *i = item(name);
            QTRY_VERIFY2(i->mapToScene(QPointF(0, 0)).x() >= 0 && i->mapToScene(QPointF(i->width(), 0)).x() <= 360, qPrintable(name));
            QVERIFY2(i->width() >= i->implicitWidth() - 1 || name == u"default-pictures"_s, qPrintable(name));
        }
    }
};

QTEST_MAIN(TestDefaultApps)
#include "tst_defaultapps.moc"
