// SPDX-License-Identifier: AGPL-3.0-or-later
// The desktop view contract (~/.config/taos/desktop.json "mode"): what every reader and writer must do.
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QtTest>

#include "desktopview.h"

class TestDesktopView : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    QString file(const QString &name) const { return m_tmp.path() + QLatin1Char('/') + name; }
    static void put(const QString &p, const QByteArray &bytes) {
        QFile f(p);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(bytes);
    }
    static QJsonObject obj(const QString &p) {
        QFile f(p);
        if (!f.open(QIODevice::ReadOnly)) return {};
        return QJsonDocument::fromJson(f.readAll()).object();
    }
private slots:
    void missingFileIsIcons() { QCOMPARE(DesktopViewFile::read(file("none.json")), QStringLiteral("icons")); }

    // Upgrade: the file every machine has today (window engine keys only) reads as icons.
    void todaysFileIsIcons() {
        const QString p = file("today.json");
        put(p, R"({"default": "desktop", "workspaces": {"1": "desktop"}})");
        QCOMPARE(DesktopViewFile::read(p), QStringLiteral("icons"));
    }

    void badValuesAreIcons() {
        const QString p = file("bad.json");
        for (const QByteArray &b : {QByteArray(R"({"mode": "tiling"})"), QByteArray(R"({"mode": 3})"), QByteArray("[1]"), QByteArray("{not json")}) {
            put(p, b);
            QCOMPARE(DesktopViewFile::read(p), QStringLiteral("icons"));
        }
        put(p, R"({"mode": "overview"})");
        QCOMPARE(DesktopViewFile::read(p), QStringLiteral("overview"));
    }

    // Writing keeps the window engine's keys and anything else (another owner's settings).
    void writeKeepsOtherKeys() {
        const QString p = file("keep.json");
        put(p, R"({"default": "tiling", "workspaces": {"2": "tiling"}, "future": {"x": 1}})");
        QVERIFY(DesktopViewFile::write(p, QStringLiteral("overview")));
        const QJsonObject o = obj(p);
        QCOMPARE(o.value("mode").toString(), QStringLiteral("overview"));
        QCOMPARE(o.value("default").toString(), QStringLiteral("tiling"));
        QCOMPARE(o.value("workspaces").toObject().value("2").toString(), QStringLiteral("tiling"));
        QCOMPARE(o.value("future").toObject().value("x").toInt(), 1);
    }

    void writeCreatesFolderAndFile() {
        const QString p = file("deep/er/desktop.json");
        QVERIFY(DesktopViewFile::write(p, QStringLiteral("icons")));
        QCOMPARE(obj(p).value("mode").toString(), QStringLiteral("icons"));
    }

    void writeRefusesBadModeAndBrokenFile() {
        const QString p = file("broken.json");
        put(p, "{broken");
        QString err;
        QVERIFY(!DesktopViewFile::write(p, QStringLiteral("overview"), &err));
        QVERIFY(err.contains("not a JSON object"));
        QFile f(p);
        QVERIFY(f.open(QIODevice::ReadOnly));
        QCOMPARE(f.readAll(), QByteArray("{broken"));   // left alone
        QVERIFY(!DesktopViewFile::write(file("x.json"), QStringLiteral("tiling"), &err));
    }

    void toggleFlipsAndWatchersFollow() {
        const QString p = file("watch.json");
        put(p, R"({"default": "desktop"})");
        DesktopView writer(p, false);
        DesktopView reader(p, true);
        QSignalSpy spy(&reader, &DesktopView::modeChanged);
        QCOMPARE(reader.mode(), QStringLiteral("icons"));
        QVERIFY(writer.toggle());
        QCOMPARE(writer.mode(), QStringLiteral("overview"));
        QTRY_COMPARE(reader.mode(), QStringLiteral("overview"));
        QVERIFY(reader.overview());
        QVERIFY(spy.count() >= 1);
        QVERIFY(writer.toggle());
        QTRY_COMPARE(reader.mode(), QStringLiteral("icons"));
        QCOMPARE(obj(p).value("default").toString(), QStringLiteral("desktop"));
    }
};

QTEST_GUILESS_MAIN(TestDesktopView)
#include "test_desktopview.moc"
