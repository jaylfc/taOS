// SPDX-License-Identifier: AGPL-3.0-or-later
// The lock screen picture: the same as the desktop (the standard) or the person's own.
#include <QtTest>
#include <sys/stat.h>
#include <unistd.h>

#include "testenv.h"
#include "testwallpapers.h"
#include "thememanager.h"

class TestLockPicture : public QObject {
    Q_OBJECT
    static ThemeManager::Options options(const TestWallpapers &w) {
        ThemeManager::Options o;
        o.transitionMs = 0;
        o.wallpaperDir = w.path();
        return o;
    }
    static QByteArray slurp(const QString &p) { QFile f(p); return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray(); }
    static void put(const QString &p, const QByteArray &d) {
        QDir().mkpath(QFileInfo(p).absolutePath());
        QFile f(p);
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(d);
    }
private slots:
    void anOldSettingsFileBehavesAsBefore() {
        TestHome h;
        TestWallpapers w;
        put(h.appearance(), R"({"theme":"graphite","mode":"dark","wallpaper":{"graphite":"dune"}})");
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QVERIFY(!m.lockWallpaperOwn());
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("dune"));   // the very same picture, taOS name included
        QVERIFY(m.setMode(QStringLiteral("light")));
        QVERIFY(!slurp(h.appearance()).contains("lockWallpaper"));
    }
    void theDesktopWithoutTheNameIsFollowedToo() {
        TestHome h;
        TestWallpapers w;
        put(h.appearance(), R"({"theme":"graphite","mode":"dark","wallpaper":{"graphite":"dune-plain"}})");
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("dune-plain"));
    }
    void anOwnPictureStaysWhenTheDesktopChanges() {
        TestHome h;
        TestWallpapers w;
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QVERIFY(m.setLockWallpaperOwn(true));
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("neural"));  // starts with what the lock showed
        QVERIFY(m.setLockWallpaper(QStringLiteral("fjord")));
        QVERIFY(m.setWallpaper(QStringLiteral("dune")));
        QVERIFY(m.setMode(QStringLiteral("light")));
        QVERIFY(m.setTheme(QStringLiteral("graphite-warm")));
        QVERIFY(m.setWindowButtons(QStringLiteral("right")));
        QVERIFY(m.lockWallpaperOwn());
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("fjord"));
        Appearance saved;
        QVERIFY(AppearanceFile::read(h.appearance(), &saved));
        QCOMPARE(saved.lockWallpaper, QStringLiteral("fjord"));
    }
    void goingBackToSameTakesTheDesktopPictureAtOnce() {
        TestHome h;
        TestWallpapers w;
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QVERIFY(m.setLockWallpaperOwn(true));
        QVERIFY(m.setLockWallpaper(QStringLiteral("fjord")));
        QVERIFY(m.setWallpaper(QStringLiteral("dune")));
        QSignalSpy spy(&m, &ThemeManager::appearanceChanged);
        QVERIFY(m.setLockWallpaperOwn(false));
        QVERIFY(spy.count() > 0);
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("dune"));
        QVERIFY(!slurp(h.appearance()).contains("lockWallpaper"));
    }
    void thePickerOffersBothVersions() {
        TestHome h;
        TestWallpapers w;
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QVERIFY(m.setLockWallpaperOwn(true));
        QCOMPARE(m.lockWallpapers().size(), 3);
        QVERIFY(m.lockWallpaperNameChoice());
        QVERIFY(m.lockWallpaperNamed());
        QVERIFY(m.setLockWallpaperNamed(false));
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("neural-plain"));
        QVERIFY(!m.lockWallpaperNamed());
        QVERIFY(m.setLockWallpaperNamed(true));
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("neural"));
        QVERIFY(!m.setLockWallpaper(QStringLiteral("/etc/passwd")));
        QVERIFY(!m.setLockWallpaper(QStringLiteral("nothing")));
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("neural"));
    }
    void aMissingOwnPictureFallsBackToTheDesktop() {
        TestHome h;
        TestWallpapers w;
        put(h.appearance(), R"({"theme":"graphite","mode":"dark","wallpaper":{"graphite":"dune"},"lockWallpaper":"gone"})");
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QVERIFY(m.lockWallpaperOwn());
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("dune"));
        // installed in the index, its file gone
        put(h.appearance(), R"({"theme":"graphite","mode":"dark","wallpaper":{"graphite":"dune"},"lockWallpaper":"fjord"})");
        QVERIFY(QFile::remove(w.path() + QStringLiteral("/fjord/dark-3840x2160.jpg")));
        QVERIFY(QFile::remove(w.path() + QStringLiteral("/fjord/light-3840x2160.jpg")));
        m.reload();
        QCOMPARE(m.lockWallpaperId(), QStringLiteral("dune"));
    }
    void aPathInTheFileIsNotRead() {
        TestHome h;
        TestWallpapers w;
        put(h.appearance(), R"({"theme":"graphite","mode":"dark","lockWallpaper":"../../etc/passwd"})");
        Theme t;
        ThemeManager m(&t, options(w));
        QVERIFY(m.start());
        QVERIFY(!m.lockWallpaperOwn());
    }
    void twoPeopleKeepTwoChoices() {
        TestHome h;
        TestWallpapers w;
        QDir().mkpath(h.mirror());
        ThemeManager::Options a = options(w), b = options(w);
        a.appearancePath = h.dir.path() + QStringLiteral("/alex/appearance.json");
        a.uid = 1001;
        b.appearancePath = h.dir.path() + QStringLiteral("/sam/appearance.json");
        b.uid = 1002;
        Theme ta, tb, tg;
        ThemeManager alex(&ta, a), sam(&tb, b);
        QVERIFY(alex.start());
        QVERIFY(sam.start());
        QVERIFY(alex.setLockWallpaperOwn(true));
        QVERIFY(alex.setLockWallpaper(QStringLiteral("fjord")));
        QVERIFY(sam.setWallpaper(QStringLiteral("dune")));
        alex.reload();
        sam.reload();
        QCOMPARE(alex.lockWallpaperId(), QStringLiteral("fjord"));
        QCOMPARE(sam.lockWallpaperId(), QStringLiteral("dune"));

        // the sign-in screen: the picture of the person selected there
        ThemeManager::Options g = options(w);
        g.role = ThemeManager::Role::Greeter;
        ThemeManager greeter(&tg, g);
        QVERIFY(greeter.start());
        QCOMPARE(greeter.signInWallpaperId(), QString());   // nobody selected: the system default picture
        greeter.previewUser(1001, getuid());
        QCOMPARE(greeter.signInWallpaperId(), QStringLiteral("fjord"));
        greeter.previewUser(1002, getuid());
        QCOMPARE(greeter.signInWallpaperId(), QStringLiteral("dune-plain"));   // its card stands where the name is
        greeter.previewUser(-1);
        QCOMPARE(greeter.signInWallpaperId(), QString());
    }
    void theSignInScreenTakesOnlyAPlainFileThePersonOwns() {
        TestHome h;
        TestWallpapers w;
        QDir().mkpath(h.mirror());
        const QString theirs = h.dir.path() + QStringLiteral("/elsewhere.json");
        put(theirs, R"({"theme":"graphite-warm","mode":"dark","lockWallpaper":"fjord"})");
        const QString mirror = h.mirror() + QStringLiteral("/1001.json");
        ThemeManager::Options g = options(w);
        g.role = ThemeManager::Role::Greeter;
        Theme t;
        ThemeManager greeter(&t, g);
        QVERIFY(greeter.start());

        QVERIFY(QFile::link(theirs, mirror));                     // a link is not followed
        greeter.previewUser(1001, getuid());
        QCOMPARE(greeter.signInWallpaperId(), QString());
        QCOMPARE(greeter.themeId(), QStringLiteral("graphite"));
        QVERIFY(QFile::remove(mirror));

        QCOMPARE(mkfifo(QFile::encodeName(mirror).constData(), 0666), 0);   // a pipe would hang the screen
        greeter.previewUser(1001, getuid());
        QCOMPARE(greeter.signInWallpaperId(), QString());
        QVERIFY(QFile::remove(mirror));

        QVERIFY(QFile::copy(theirs, mirror));                     // somebody else's file under this person's number
        greeter.previewUser(1001, getuid() + 1);
        QCOMPARE(greeter.signInWallpaperId(), QString());
        greeter.previewUser(1001, getuid());
        QCOMPARE(greeter.signInWallpaperId(), QStringLiteral("fjord"));
    }
};

QTEST_MAIN(TestLockPicture)
#include "test_lockpicture.moc"
