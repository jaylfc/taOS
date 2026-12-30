// SPDX-License-Identifier: AGPL-3.0-or-later
// The limits on the dock's window pictures: taken only while the panel is open, held in memory only, never while the
// screen is locked or the lock state is unknown, never of a window that forbids it. These are the dock's own limits:
// the grant that lets KWin answer at all cannot express them. (Closing and a locked screen with the panel open:
// test_dockpreviews.cpp.)
#include <QDirIterator>
#include <cstring>
#include <vector>
#include <unistd.h>

#include "dockpreviews_rig.h"
#include "lockwatch.h"

class DockPreviewLimits : public QObject, PreviewRig {
    Q_OBJECT
    // Opens the panel with slow pictures and returns once KWin has been asked for window 1, its pixels still to come.
    void openWithAPictureOnTheWay() {
        shot->delayMs = 800;
        openOn(QStringLiteral("foot"));
        QTRY_VERIFY(shot->asked.contains(QStringLiteral("{uuid-1}")));
        QVERIFY(!previews->pictures().contains(QStringLiteral("1")));
    }
    static long residentKiB() {
        QFile f(QStringLiteral("/proc/self/statm"));
        return f.open(QIODevice::ReadOnly) ? f.readAll().split(' ').value(1).toLong() * (sysconf(_SC_PAGESIZE) / 1024) : 0;
    }
    void aboutToLock() {
        service.send(QDBusMessage::createSignal(QStringLiteral("/org/freedesktop/ScreenSaver"),
                                                QStringLiteral("org.kde.screensaver"), QStringLiteral("AboutToLock")));
    }
private slots:
    void initTestCase() { start(); }
    void cleanupTestCase() { stop(); }
    void init() { reset(); }

    // HOME, the XDG folders and TMPDIR are all inside one empty folder of this run (main): a picture saved, cached or
    // spooled by the dock would show up there. First, so that nothing an earlier test took is already lying about.
    void picturesAreNeverWrittenToDisk() {
        const auto files = [] {
            QStringList out;
            QDirIterator it(qEnvironmentVariable("HOME"), QDir::Files | QDir::Hidden | QDir::System, QDirIterator::Subdirectories);
            while (it.hasNext()) out << it.next();
            out.sort();
            return out;
        };
        const QStringList before = files();   // the rig's own settings and window list
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE(previews->pictures().size(), 3);
        QTRY_VERIFY(inPanel(QStringLiteral("dock-preview-picture:1")));
        QTest::qWait(300);
        previews->dismiss();
        QStringList written = files();
        for (const QString &f : before) written.removeAll(f);
        QVERIFY2(written.isEmpty(), qPrintable(written.join(QLatin1Char(' '))));
    }
    void aWindowThatForbidsCaptureWhileItsPictureIsComingGetsNone() {
        openWithAPictureOnTheWay();
        QVector<WindowInfo> w = usual();
        w[0].noCapture = true;
        setWindows(w);
        QTRY_COMPARE_WITH_TIMEOUT(previews->pictures().size(), 2, 5000);   // the others arrive after it
        QVERIFY(!previews->pictures().contains(QStringLiteral("1")));
        QCOMPARE(previews->store()->size(), 2);
    }
    void aWindowClosedWhileItsPictureIsComingLeavesNone() {
        openWithAPictureOnTheWay();
        QVector<WindowInfo> w = usual();
        w.removeFirst();
        setWindows(w);
        QTRY_COMPARE_WITH_TIMEOUT(previews->pictures().size(), 2, 5000);
        QVERIFY(!previews->pictures().contains(QStringLiteral("1")));
        QCOMPARE(previews->store()->size(), 2);
    }
    void lockingWhileAPictureIsComingKeepsNone() {
        openWithAPictureOnTheWay();
        saver->set(true, service);
        QTRY_VERIFY(!previews->isOpen());
        QTest::qWait(1200);
        QCOMPARE(previews->store()->size(), 0);
        QVERIFY(previews->pictures().isEmpty());
        QCOMPARE(shot->asked.size(), 1);
    }
    // kscreenlocker says AboutToLock when a lock begins and ActiveChanged only once it stands, and answers
    // GetActive with false in between: the dock must stop at the first of the two.
    void aLockThatHasBegunAsksForNoFurtherPicture() {
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE(previews->pictures().size(), 3);
        aboutToLock();
        QTRY_VERIFY(!previews->isOpen());
        QCOMPARE(previews->store()->size(), 0);
        const int asked = shot->asked.size();
        over(QStringLiteral("foot"));
        QTest::qWait(2600);   // longer than the panel's refresh
        QVERIFY(!previews->isOpen());
        QCOMPARE(shot->asked.size(), asked);
        saver->set(true, service);
    }
    void aLockThatNeverStandsDoesNotStayLocked() {
        Taos::Pairing::LockWatch watch(bus.connect(QStringLiteral("previews-watch")), 100);
        watch.start();
        QTRY_VERIFY(!watch.locked());
        aboutToLock();
        QTRY_VERIFY(watch.locked());
        QTRY_VERIFY_WITH_TIMEOUT(!watch.locked(), 3000);   // GetActive still says no: the lock failed
    }
    // KWin 6.3.6 writes through a buffer it does not flush onto a full pipe, so the last bytes (16 KiB at most) of
    // a picture can be lost. The rows that came are the picture; a picture that lost more than that is none.
    void aPictureThatLostItsLastRowsIsStillShown() {
        shot->cut = 4 * 960 * 4;   // four rows of the 960 wide picture
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE_WITH_TIMEOUT(previews->pictures().size(), 3, 5000);
    }
    void aPictureCutShorterThanThatIsNone() {
        shot->cut = 200 * 960 * 4;
        openOn(QStringLiteral("foot"));
        QTest::qWait(800);
        QCOMPARE(shot->asked.size(), 3);
        QVERIFY(previews->pictures().isEmpty());
    }
    // The panel's view and its pictures are freed on closing, but glibc keeps freed pages unless told to give them
    // back: on a real desktop the dock stayed some 50 MB larger. 56 MB of holes between kept blocks stand in for them.
    void closingThePanelGivesTheMemoryBack() {
#ifdef __GLIBC__
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE(previews->pictures().size(), 3);
        std::vector<char *> blocks(2048);
        for (char *&b : blocks) { b = static_cast<char *>(malloc(32 * 1024)); memset(b, 1, 32 * 1024); }
        for (size_t i = 0; i < blocks.size(); ++i)
            if (i % 8 != 7) free(blocks[i]);
        const long held = residentKiB();
        previews->dismiss();
        const auto back = [held] { return held - residentKiB() > 40 * 1024; };
        QTRY_VERIFY_WITH_TIMEOUT(back(), 4000);
        for (size_t i = 7; i < blocks.size(); i += 8) free(blocks[i]);
#endif
    }
    void anUnknownLockStateAsksForNoPicture() {
        QVERIFY(service.unregisterService(QStringLiteral("org.freedesktop.ScreenSaver")));
        QTest::qWait(200);
        over(QStringLiteral("foot"));
        QTest::qWait(500);
        const int asked = shot->asked.size();
        const bool open = previews->isOpen();
        QVERIFY(service.registerService(QStringLiteral("org.freedesktop.ScreenSaver")));
        QVERIFY(!open);
        QCOMPARE(asked, 0);
    }
};

int main(int argc, char **argv) {
    QTemporaryDir home;
    for (const char *name : {"HOME", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"})
        qputenv(name, home.path().toLocal8Bit());
    qputenv("QML_DISABLE_DISK_CACHE", "1");   // compiled QML is not a picture
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    DockPreviewLimits t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_dockpreviewslimits.moc"
