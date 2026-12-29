// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QGuiApplication>
#include <QIcon>
#include <QImage>
#include <QSignalSpy>
#include <QtTest>

#include <fcntl.h>
#include <sys/stat.h>

#include "controller.h"
#include "iconprovider.h"
#include "iconwatch.h"
#include "rowmodel.h"

using namespace taos::launcher;
using namespace taos::search;

class TestIcons : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    static void svg(const QString &path) {
        QDir().mkpath(QFileInfo(path).absolutePath());
        QFile f(path);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64'><rect width='64' height='64' fill='#2f9e6f'/></svg>");
    }
    static bool writeBytes(const QString &path, const QByteArray &bytes) {
        QFile f(path);
        return f.open(QIODevice::WriteOnly) && f.write(bytes) == bytes.size();
    }
    static bool readTimes(const QString &folder, struct stat *st) {
        return ::stat(QFile::encodeName(folder).constData(), st) == 0;
    }
    static bool writeTimes(const QString &folder, const struct stat &st) {
        const struct timespec ts[2] = { st.st_atim, st.st_mtim };
        return ::utimensat(AT_FDCWD, QFile::encodeName(folder).constData(), ts, 0) == 0;
    }
private slots:
    void initTestCase() {
        // a bare icon tree with no index.theme: a build tree or a bare prefix, which the dock already copes with
        svg(m_tmp.path() + "/icons/hicolor/scalable/apps/bare-app.svg");
        svg(m_tmp.path() + "/icons/hicolor/scalable/apps/my.taos.settings.svg");
        svg(m_tmp.path() + "/pixmaps/legacy-app.svg");
        svg(m_tmp.path() + "/abs/direct.svg");
        QIcon::setThemeSearchPaths(QIcon::themeSearchPaths() << m_tmp.path() + "/icons");
        qputenv("TAOS_PIXMAP_DIRS", (m_tmp.path() + "/pixmaps").toUtf8());
        clearIconCache();
    }
    void absolutePathResolvesWhenTheFileExists() {
        QVERIFY(hasIcon(m_tmp.path() + "/abs/direct.svg"));
        QVERIFY(!hasIcon(m_tmp.path() + "/abs/missing.svg"));
    }
    void bareHicolorTreeResolvesLikeTheDock() {
        QVERIFY(hasIcon("bare-app"));
        QVERIFY(hasIcon("my.taos.settings"));
        QVERIFY(!resolveIcon("bare-app").isNull());
    }
    void caseInsensitiveRetry() { QVERIFY(hasIcon("Bare-App")); }
    void pixmapsFolderIsSearched() { QVERIFY(hasIcon("legacy-app")); }
    void unknownIsNotAnIconSoTheMenuDrawsItsFallback() {
        QVERIFY(!hasIcon("odd-missing-icon"));
        QVERIFY(!hasIcon(""));
        QCOMPARE(RowModel::iconUrl("odd-missing-icon"), QString());
    }
    void rowModelAndProviderAgree() {
        for (const QString &n : { QStringLiteral("bare-app"), QStringLiteral("legacy-app"), m_tmp.path() + "/abs/direct.svg" }) {
            const QString url = RowModel::iconUrl(n);
            QVERIFY2(!url.isEmpty(), qPrintable(n));
            IconProvider p;
            QSize sz;
            const QPixmap pm = p.requestPixmap(url.mid(QString("image://icon/").size()), &sz, QSize(48, 48));
            QVERIFY2(!pm.isNull() && pm.width() > 1, qPrintable(n));
            QCOMPARE(pm.toImage().pixelColor(pm.width() / 2, pm.height() / 2).green(), 0x9e);
        }
    }
    // An app installed while the launcher runs: the miss it remembered is forgotten by itself.
    void anIconInstalledLaterIsFoundWithoutARestart() {
        SearchEngine engine;
        Controller ctl(&engine, std::make_shared<Frecency>(m_tmp.path() + "/f.json"));
        QVERIFY(!hasIcon("installed-later"));
        QCOMPARE(RowModel::iconUrl("installed-later"), QString());
        svg(m_tmp.path() + "/icons/hicolor/scalable/apps/installed-later.svg");
        QTRY_VERIFY_WITH_TIMEOUT(!RowModel::iconUrl("installed-later").isEmpty(), 5000);
        const QString url = RowModel::iconUrl("installed-later");
        IconProvider p;
        QSize sz;
        QCOMPARE(p.requestPixmap(url.mid(QString("image://icon/").size()), &sz, QSize(48, 48)).toImage().pixelColor(24, 24).green(), 0x9e);
    }
    void theCacheIsClearedWhenAnAppAppears() {
        QVERIFY(!hasIcon("late-app"));
        svg(m_tmp.path() + "/icons/hicolor/scalable/apps/late-app.svg");
        clearIconCache();
        QVERIFY(hasIcon("late-app"));
    }
    // A second icon in the same clock step: the folder's time is put back, so only the new name can give it away.
    void an_icon_in_the_same_clock_step_is_noticed() {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString folder = dir.path();
        struct stat st{};
        QVERIFY(readTimes(folder, &st));
        taos::IconWatch watch({folder});
        QSignalSpy spy(&watch, &taos::IconWatch::changed);
        QVERIFY(writeBytes(folder + QStringLiteral("/app.svg"), "<svg xmlns='http://www.w3.org/2000/svg'/>"));
        QVERIFY(writeTimes(folder, st));
        QVERIFY(spy.wait(3000));
    }
    // An icon replaced under the same name: the names do not change, the folder's time does, and that still counts.
    void a_touch_without_a_change_of_names_still_counts() {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString folder = dir.path();
        QVERIFY(writeBytes(folder + QStringLiteral("/app.svg"), "one"));
        struct stat st{};
        QVERIFY(readTimes(folder, &st));
        taos::IconWatch watch({folder});
        QSignalSpy spy(&watch, &taos::IconWatch::changed);
        struct stat moved = st;
        moved.st_mtim.tv_sec += 2;
        QVERIFY(writeTimes(folder, moved));
        QVERIFY(spy.wait(3000));
    }
    // A file that is gone again, with the folder's times put back, is not a change.
    void nothing_new_sends_nothing() {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString folder = dir.path();
        struct stat st{};
        QVERIFY(readTimes(folder, &st));
        taos::IconWatch watch({folder});
        QSignalSpy spy(&watch, &taos::IconWatch::changed);
        const QString path = folder + QStringLiteral("/temp.svg");
        QVERIFY(writeBytes(path, "x"));
        QVERIFY(QFile::remove(path));
        QVERIFY(writeTimes(folder, st));
        QVERIFY(!spy.wait(1000));
        QCOMPARE(spy.count(), 0);
    }
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    TestIcons t;
    return QTest::qExec(&t, argc, argv);
}
#include "launcher_test_icons.moc"
