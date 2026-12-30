// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Desktop and windows > Window frame: auroraerc as KWin's taOS decoration reads it, and the word to KWin.
#include <QSignalSpy>
#include <QtTest>

#include "fakebluez.h"
#include "rig.h"

using namespace TaosSettings;

class FakeKWin : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.kde.KWin")
public:
    int asked = 0;
public slots:
    void reconfigure() { ++asked; }
};

class TestFrameSettings : public QObject {
    Q_OBJECT
    static void put(const QString &file, const QByteArray &text)
    {
        QDir().mkpath(QFileInfo(file).absolutePath());
        QFile f(file);
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(text);
    }
    static QByteArray get(const QString &file)
    {
        QFile f(file);
        return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
    }
    static QString noBus() { return QStringLiteral("unix:path=/nonexistent/taos-test-bus"); }

private slots:
    void withoutAFileItIsIslands()
    {
        Rig r;
        QCOMPARE(r.ctx->frame()->style(), QStringLiteral("islands"));
        QCOMPARE(r.ctx->frame()->hideInactive(), false);
        QVERIFY(!QFile::exists(r.path("config/auroraerc")));   // looking writes nothing
    }

    void aChoiceKeepsEveryOtherLine()
    {
        QTemporaryDir d;
        const QString file = d.path() + "/auroraerc";
        put(file, "# mine\n[Other]\nstyle=kept\n\n[taos]\nstyle=islands\nhideInactive=true\nmore=1\n\n[Last]\na=b\n");
        FrameSettings f(file, noBus(), false);
        QCOMPARE(f.hideInactive(), true);
        QSignalSpy told(&f, &FrameSettings::changed);
        QVERIFY(f.set("style", "glass"));
        QVERIFY(told.count() >= 1);
        QCOMPARE(f.style(), QStringLiteral("glass"));
        QCOMPARE(get(file), QByteArray("# mine\n[Other]\nstyle=kept\n\n[taos]\nstyle=glass\nhideInactive=true\nmore=1\n\n[Last]\na=b\n"));
    }

    void aFileWithoutTheGroupGetsIt()
    {
        QTemporaryDir d;
        const QString file = d.path() + "/auroraerc";
        put(file, "[Other]\na=b\n");
        FrameSettings f(file, noBus(), false);
        QVERIFY(f.set("hideInactive", true));
        QCOMPARE(get(file), QByteArray("[Other]\na=b\n\n[taos]\nhideInactive=true\n"));
    }

    void onlyKnownValuesAreTaken()
    {
        QTemporaryDir d;
        const QString file = d.path() + "/auroraerc";
        put(file, "[taos]\nstyle=marble\n");
        FrameSettings f(file, noBus(), false);
        QCOMPARE(f.style(), QStringLiteral("islands"));   // as the decoration reads it
        QVERIFY(!f.set("style", "marble"));
        QVERIFY(!f.set("hideInactive", "maybe"));
        QVERIFY(!f.set("colour", "red"));
        QCOMPARE(get(file), QByteArray("[taos]\nstyle=marble\n"));
    }

    void aRefusedWriteIsSaid()
    {
        QTemporaryDir d;
        const QString file = d.path() + "/auroraerc";
        QVERIFY(QDir().mkpath(file));   // a folder stands where the file should be
        FrameSettings f(file, noBus(), false);
        QSignalSpy told(&f, &FrameSettings::changed);
        QVERIFY(!f.set("style", "glass"));
        QVERIFY(!f.errorText().isEmpty());
        QCOMPARE(told.count(), 1);
        QCOMPARE(f.style(), QStringLiteral("islands"));
    }

    void aChangeFromOutsideShows()
    {
        Rig r;
        QSignalSpy told(r.ctx->frame(), &FrameSettings::changed);
        put(r.path("config/auroraerc"), "[taos]\nstyle=glass\n");
        QTRY_COMPARE(r.ctx->frame()->style(), QStringLiteral("glass"));
        QVERIFY(told.count() >= 1);
    }

    void kwinIsToldAtOnce()
    {
        PrivateBus bus;
        if (!bus.start()) QSKIP("no dbus-daemon");
        QTemporaryDir d;
        FrameSettings before(d.path() + "/auroraerc", bus.address(), false);
        QVERIFY(!before.noteText().isEmpty());   // no KWin: said that it counts from the next sign-in
        QDBusConnection c = bus.connect(QStringLiteral("fakekwin"));
        FakeKWin kwin;
        QVERIFY(c.registerObject("/KWin", &kwin, QDBusConnection::ExportAllSlots));
        QVERIFY(c.registerService("org.kde.KWin"));
        FrameSettings f(d.path() + "/auroraerc", bus.address(), false);
        QVERIFY(f.noteText().isEmpty());
        QVERIFY(f.set("style", "glass"));
        QTRY_COMPARE(kwin.asked, 1);
    }

    void searchFindsIt()
    {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        for (const char *word : {"glass", "decoration", "title bar"}) {
            QStringList ids;
            for (const QVariant &v : c->search(QString::fromLatin1(word))) ids << v.toMap()["id"].toString();
            QVERIFY2(ids.contains("desktop.frame"), word);
        }
        QCOMPARE(c->sectionOf(QStringLiteral("desktop.hide")), QStringLiteral("desktop"));
    }
};

QTEST_MAIN(TestFrameSettings)
#include "tst_framesettings.moc"
