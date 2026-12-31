// SPDX-License-Identifier: AGPL-3.0-or-later
#include "apphost.h"

using namespace Qt::StringLiterals;

class TstWeatherUi : public QObject {
    Q_OBJECT
    std::unique_ptr<AppHost> m_host;
    QQuickWindow *m_win = nullptr;

    bool open(int w, int h) {
        m_win = nullptr;
        m_host.reset(new AppHost(QUrl(QStringLiteral("http://127.0.0.1:1")), QStringLiteral("nobody"),
                                 QStringLiteral("nothing"), QStringLiteral("my.taos.weather")));
        m_win = m_host->load(QStringLiteral("qrc:/my.taos.weather/Main.qml"));
        if (!m_win) return false;
        m_win->resize(w, h);
        return waitFor([&] { return m_win->width() == w && m_win->height() == h; });
    }

private Q_SLOTS:
    void cleanupTestCase() { m_host.reset(); }

    void opens_data() {
        QTest::addColumn<int>("w");
        QTest::addColumn<int>("h");
        QTest::newRow("desktop") << 1440 << 900;
        QTest::newRow("phone") << 412 << 915;
    }
    void opens() {
        QFETCH(int, w);
        QFETCH(int, h);
        QVERIFY(open(w, h));
        QTest::qWait(200);
    }
};
QTEST_MAIN(TstWeatherUi)
#include "tst_weather_ui.moc"
