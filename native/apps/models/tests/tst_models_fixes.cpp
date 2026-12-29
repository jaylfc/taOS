// SPDX-License-Identifier: AGPL-3.0-or-later
// Faults found in review, each driven the way a person meets it: real presses and
// keys on the Models window, against the fake controller. No check prints a key.
// TAOS_SHOT_DIR=<dir> also saves the states as pictures (1440x900 and 412x915).
#include <QCryptographicHash>

#include "apphost.h"
#include "modelscatalogengine.h"
#include "providersengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::ModelsCatalogEngine;
using Taos::Apps::ProvidersEngine;

namespace {
const QString KEY = u"sk-test-NOT-A-KEY-fixes-2207"_s;
const QString OLD = u"This controller cannot change the order yet. Update it first."_s;
const QString RANGE = u"Enter a number between 1 and 999."_s;
}

class TstModelsFixes : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visible(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    bool shown(const QString &name)
    {
        return waitFor([&] { auto *i = visible(name); return i && i->height() > 0; });
    }
    bool gone(const QString &name) { return waitFor([&] { return !visible(name); }); }
    /// Scroll whatever holds it so that it is on the window, as a person would.
    void reveal(const QString &name)
    {
        QQuickItem *item = visible(name);
        for (QQuickItem *p = item ? item->parentItem() : nullptr; p; p = p->parentItem()) {
            if (!p->inherits("QQuickFlickable"))
                continue;
            const double y = item->mapToItem(p, QPointF(0, 0)).y(), room = p->height() - item->height();
            if (y < 0 || y > room)
                p->setProperty("contentY", p->property("contentY").toDouble() + y - room / 2);
        }
    }
    void tap(const QString &name) // a real press, once the window is up and the control takes it
    {
        QVERIFY2(shown(name), qPrintable(name));
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        QVERIFY2(waitFor([&] { return visible(name) && visible(name)->isEnabled(); }), qPrintable(name));
        QTest::qWait(400); // a sheet or a first layout settles
        reveal(name);
        QTest::qWait(100);
        QTest::mouseClick(m_win, Qt::LeftButton, {}, visible(name)->mapToScene(QPointF(22, 14)).toPoint());
    }
    /// Replace what a field holds with `what`, by keys.
    void type(const QString &name, const QString &what)
    {
        tap(name);
        QTest::keyClick(m_win, Qt::Key_A, Qt::ControlModifier);
        QTest::keyClick(m_win, Qt::Key_Delete);
        for (const QChar c : what)
            QTest::keyClick(m_win, c.toLatin1());
    }
    QString prop(const QString &name, const char *p)
    {
        auto *i = visible(name);
        return i ? i->property(p).toString() : QString();
    }
    QString textOf(const QString &name) { return prop(name, "text"); }
    QObject *engine() { return m_win->findChild<QObject *>(u"providers"_s); }
    QString busy() { return engine()->property("busy").toString(); }
    bool idle() { return waitFor([&] { return busy().isEmpty(); }, 15000); }
    QJsonObject stats() { return QJsonDocument::fromJson(m_fake->get("/__fake/stats")).object(); }
    QJsonObject serverRow(const QString &name)
    {
        for (const QJsonValue &v : stats().value(u"providers"_s).toArray())
            if (v.toObject().value(u"name"_s).toString() == name)
                return v.toObject();
        return {};
    }
    QString secretSha(const QString &n) { return stats().value(u"secrets"_s).toObject().value(n).toString(); }
    int changes()
    {
        int n = 0;
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/calls")).array())
            n += !v.toString().startsWith(u"GET "_s);
        return n;
    }
    void grab(const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_SHOT_DIR");
        if (dir.isEmpty())
            return;
        QTest::mouseMove(m_win, QPoint(m_win->width() / 2, m_win->height() - 2)); // off the title bar's buttons
        QTest::qWait(600);
        QVERIFY(m_win->grabWindow().save(u"%1/%2-%3-dark.png"_s.arg(dir, name).arg(m_win->width())));
    }
    static QList<QSize> sizes()
    {
        if (qEnvironmentVariableIsSet("TAOS_SHOT_DIR"))
            return {QSize(1440, 900), QSize(412, 915)};
        return {QSize(1240, 800)};
    }
    void fresh(const QJsonObject &config = {})
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, u"design"_s}, {u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.models"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void open(const QString &page = u"cloud"_s, const QJsonObject &config = {}, QSize size = {1240, 800})
    {
        fresh(config);
        m_win = m_host->load(u"qrc:/my.taos.models/Main.qml"_s);
        QVERIFY(m_win);
        m_win->setProperty("activePage", page);
        m_win->resize(size);
        QVERIFY(waitFor([&] { return m_win->width() == size.width(); }));
    }
    /// The provider's own page, on whatever size the window has.
    void provider(const QString &name)
    {
        QVERIFY(waitFor([&] { return engine()->property("loaded").toBool(); }));
        QMetaObject::invokeMethod(engine(), "select", Q_ARG(QString, name));
        QVERIFY(shown(u"providerName"_s));
    }
    void follow(const QStringList &args) // what a second start of the app sends
    {
        QVERIFY(QMetaObject::invokeMethod(m_win, "follow", Q_ARG(QVariant, QVariant(args))));
    }
    static QJsonArray sharedRows(const QJsonArray &rows)
    {
        QJsonArray out = rows;
        out.append(QJsonObject{{u"name"_s, u"Twin"_s}, {u"type"_s, u"deepseek"_s}, {u"url"_s, u"http://twin"_s},
                               {u"category"_s, u"cloud"_s}, {u"source"_s, u"local"_s}, {u"status"_s, u"ok"_s},
                               {u"api_key_secret"_s, u"provider-DeepSeek-key"_s}});
        return out;
    }
    void share() // a second provider on DeepSeek's saved key
    {
        fresh();
        const QJsonArray rows = sharedRows(stats().value(u"providers"_s).toArray());
        m_win = m_host->load(u"qrc:/my.taos.models/Main.qml"_s);
        QVERIFY(m_win);
        QVERIFY(waitFor([&] { return engine()->property("loaded").toBool(); }));
        m_fake->config({{u"providers"_s, rows}});
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void an_older_controller_that_ignores_the_order_is_not_success()
    {
        for (const QSize size : sizes()) {
            open(u"cloud"_s, {{u"priority_ignored"_s, true}}, size);
            provider(u"OpenRouter"_s);
            tap(u"changePriority"_s);
            type(u"editField"_s, u"5"_s);
            tap(u"editAccept"_s);
            QVERIFY(idle());
            QTest::qWait(300);
            QCOMPARE(textOf(u"editError"_s).isEmpty() ? prop(u"editError"_s, "title") : textOf(u"editError"_s), OLD);
            QVERIFY(visible(u"editField"_s));
            QVERIFY2(prop(u"priorityRow"_s, "detail").startsWith(u"99 "_s), qPrintable(prop(u"priorityRow"_s, "detail")));
            grab(u"priority-old-controller"_s);
        }
    }

    void a_newer_controller_takes_the_order()
    {
        open();
        provider(u"OpenRouter"_s);
        tap(u"changePriority"_s);
        type(u"editField"_s, u"5"_s);
        tap(u"editAccept"_s);
        QVERIFY(gone(u"editField"_s));
        QVERIFY(waitFor([&] { return prop(u"priorityRow"_s, "detail").startsWith(u"5 "_s); }));
        QCOMPARE(serverRow(u"OpenRouter"_s).value(u"priority"_s).toInt(), 5);
    }

    void an_order_out_of_range_says_what_is_wanted_data()
    {
        QTest::addColumn<QString>("typed");
        for (const char *t : {"0", "1000", "abc", "12abc", "1.5", ""})
            QTest::newRow(*t ? t : "empty") << QString::fromLatin1(t);
    }
    void an_order_out_of_range_says_what_is_wanted()
    {
        QFETCH(QString, typed);
        for (const QSize size : sizes()) {
            open(u"cloud"_s, {}, size);
            provider(u"OpenRouter"_s);
            tap(u"changePriority"_s);
            type(u"editField"_s, typed);
            QTest::keyClick(m_win, Qt::Key_Return);
            QVERIFY(shown(u"editError"_s));
            QCOMPARE(prop(u"editError"_s, "title"), RANGE);
            QVERIFY(visible(u"editField"_s));
            QCOMPARE(changes(), 0);
            if (typed == u"1000"_s)
                grab(u"priority-out-of-range"_s);
        }
    }

    void downloads_keep_the_order_they_started_in()
    {
        QJsonObject running;
        // name, start: two share a start and go by name
        const QList<std::pair<QString, double>> rows{{u"golf"_s, 70}, {u"alpha"_s, 40}, {u"echo"_s, 10},
            {u"delta"_s, 40}, {u"hotel"_s, 20}, {u"bravo"_s, 60}, {u"foxtrot"_s, 30}, {u"charlie"_s, 50}};
        for (const auto &[n, at] : rows)
            running.insert(u"dl-"_s + n, QJsonObject{{u"id"_s, u"dl-"_s + n}, {u"started_at"_s, at},
                                                     {u"percent"_s, 1}, {u"status"_s, u"downloading"_s}});
        fresh({{u"downloads"_s, running}});
        ModelsCatalogEngine catalog;
        catalog.setSession(&m_host->session());
        catalog.setRunning(true);
        QVERIFY(waitFor([&] { return catalog.activeDownloads().size() == 8; }));
        catalog.startDownload(u"zulu"_s, u"q4"_s); // started now: after the ones already running
        catalog.startDownload(u"mike"_s, u"q4"_s);
        auto order = [&] {
            QStringList out;
            for (const QVariant &v : catalog.activeDownloads())
                out << v.toMap().value(u"downloadId"_s).toString();
            return out.join(u' ');
        };
        const QString want = u"dl-echo dl-hotel dl-foxtrot dl-alpha dl-delta dl-charlie dl-bravo dl-golf dl-zulu dl-mike"_s;
        QVERIFY(waitFor([&] { return order().contains(u"dl-zulu"_s) && order().contains(u"dl-mike"_s); }));
        QCOMPARE(order(), want);
        QTest::qWait(1800); // one poll later
        QCOMPARE(order(), want);
    }

    void retry_is_not_offered_when_the_model_is_not_known()
    {
        for (const QSize size : sizes()) {
            open(u"computers"_s, {{u"downloads"_s, QJsonObject{{u"dl-x"_s, QJsonObject{{u"id"_s, u"dl-x"_s},
                     {u"percent"_s, 10}, {u"status"_s, u"downloading"_s}}}}}}, size);
            QVERIFY(shown(u"dismissDownloadBtn_0"_s) || visible(u"activeDownloadsSection"_s));
            QVERIFY(shown(u"activeDownloadsSection"_s));
            m_fake->config({{u"downloads"_s, QJsonObject()}}); // the progress route now answers 404
            QVERIFY(waitFor([&] { return visible(u"dismissDownloadBtn_0"_s) != nullptr; }, 15000));
            QVERIFY(!visible(u"retryDownloadBtn_0"_s));
            // nor may the words ask for what is not there
            const QString said = m_win->findChild<QObject *>(u"modelsCatalog"_s)->property("activeDownloads")
                                     .toList().first().toMap().value(u"error"_s).toString();
            QVERIFY2(!said.contains(u"retry"_s, Qt::CaseInsensitive), qPrintable(said));
            grab(u"download-failed-no-retry"_s);
            tap(u"dismissDownloadBtn_0"_s);
            QVERIFY(gone(u"activeDownloadsSection"_s));
        }
    }

    void retry_works_for_a_known_model()
    {
        open(u"computers"_s, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/models/download"_s},
                 {u"method"_s, u"POST"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        tap(u"downloadBtn_qwen3-8b"_s);
        tap(u"retryDownloadBtn_0"_s);
        QVERIFY(gone(u"retryDownloadBtn_0"_s));
        QVERIFY(visible(u"activeDownloadsSection"_s));
    }

    void a_licence_answer_without_accepted_is_not_an_error()
    {
        open(u"offline"_s, {{u"accept_reply"_s, QJsonObject{{u"ok"_s, true}}}});
        tap(u"acceptLicenceBtn"_s);
        QTest::qWait(600);
        QVERIFY2(!visible(u"offlineError"_s), qPrintable(prop(u"offlineError"_s, "title")));
        QVERIFY(gone(u"offlineLicenceCard"_s));
    }

    void a_licence_answer_that_says_no_is_an_error()
    {
        open(u"offline"_s, {{u"accept_reply"_s, QJsonObject{{u"accepted"_s, false}}}});
        tap(u"acceptLicenceBtn"_s);
        QVERIFY(shown(u"offlineError"_s));
        QVERIFY(visible(u"offlineLicenceCard"_s));
    }

    void add_a_computer_says_when_cluster_does_not_open()
    {
        // nothing but these folders on PATH: a real taos-cluster must never be started from here
        QTemporaryDir none, stub;
        const QByteArray path = qgetenv("PATH");
        for (const QSize size : sizes()) {
            open(u"computers"_s, {}, size);
            qputenv("PATH", none.path().toUtf8());
            tap(u"addComputerBtn"_s);
            const bool said = shown(u"addComputerError"_s);
            grab(u"add-computer-failed"_s);
            qputenv("PATH", path);
            QVERIFY(said);
        }
        QFile f(stub.filePath(u"taos-cluster"_s));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("#!/bin/sh\nexit 0\n");
        f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        f.close();
        qputenv("PATH", stub.path().toUtf8());
        tap(u"addComputerBtn"_s);
        const bool cleared = gone(u"addComputerError"_s);
        qputenv("PATH", path);
        QVERIFY(cleared);
    }

    void a_check_in_flight_is_not_shown_under_another_provider()
    {
        open(u"cloud"_s, {{u"delay_ms"_s, 3000}, {u"delay_path"_s, u"/api/providers/test"_s}});
        provider(u"OpenRouter"_s);
        tap(u"checkNow"_s);
        QVERIFY(waitFor([&] { return textOf(u"statusLine"_s) == u"Checking..."_s; }));
        tap(u"provider_DeepSeek"_s);
        QVERIFY(waitFor([&] { return textOf(u"providerName"_s) == u"DeepSeek"_s; }));
        QVERIFY(busy() == u"check"_s);
        QVERIFY2(textOf(u"statusLine"_s) != u"Checking..."_s, "DeepSeek says it is being checked");
        QVERIFY(idle());
    }

    void a_refusal_waits_for_its_own_provider()
    {
        open(u"cloud"_s, {{u"delay_ms"_s, 1500}, {u"delay_path"_s, u"/api/providers/OpenRouter"_s},
                          {u"fail"_s, QJsonObject{{u"path"_s, u"/api/providers/OpenRouter"_s},
                               {u"method"_s, u"PATCH"_s}, {u"status"_s, 400}}}});
        provider(u"OpenRouter"_s);
        tap(u"useSwitch"_s);
        tap(u"provider_DeepSeek"_s);
        QVERIFY(waitFor([&] { return textOf(u"providerName"_s) == u"DeepSeek"_s; }));
        QVERIFY(idle());
        QTest::qWait(300);
        QVERIFY2(!visible(u"actionError"_s), "OpenRouter's refusal is under DeepSeek");
        tap(u"provider_OpenRouter"_s);
        QVERIFY(shown(u"actionError"_s));
    }

    void a_removal_is_said_with_its_name()
    {
        fresh();
        ProvidersEngine eng;
        eng.setSession(&m_host->session());
        eng.setRunning(true);
        QVERIFY(waitFor([&] { return eng.loaded() && !eng.loading(); }));
        eng.remove(u"OpenRouter"_s, true);
        QVERIFY(waitFor([&] { return eng.busy().isEmpty(); }));
        QVERIFY2(eng.notice().contains(u"OpenRouter"_s), qPrintable(eng.notice()));
    }

    void a_sheet_does_not_stay_open_under_another_provider_data()
    {
        QTest::addColumn<QString>("opener");
        QTest::addColumn<QString>("inside");
        QTest::newRow("key") << u"replaceKey"_s << u"editField"_s;
        QTest::newRow("remove") << u"removeProvider"_s << u"confirmDetail"_s;
    }
    void a_sheet_does_not_stay_open_under_another_provider()
    {
        QFETCH(QString, opener);
        QFETCH(QString, inside);
        open();
        provider(u"OpenRouter"_s);
        tap(opener);
        QVERIFY(shown(inside));
        follow({u"--provider"_s, u"DeepSeek"_s});
        QVERIFY(waitFor([&] { return textOf(u"providerName"_s) == u"DeepSeek"_s; }));
        QVERIFY2(gone(inside), "the sheet of OpenRouter is still open");
    }

    void a_refused_start_and_stop_are_said_data()
    {
        QTest::addColumn<QString>("verb");
        QTest::addColumn<int>("status");
        QTest::addColumn<QString>("words");
        QTest::newRow("start 504") << u"start"_s << 504 << u"It could not be started."_s;
        QTest::newRow("stop 500") << u"stop"_s << 500 << u"It could not be stopped."_s;
    }
    void a_refused_start_and_stop_are_said()
    {
        QFETCH(QString, verb);
        QFETCH(int, status);
        QFETCH(QString, words);
        open(u"computers"_s);
        provider(u"Ollama"_s);
        tap(u"autoSwitch"_s);
        QVERIFY(idle());
        QVERIFY(waitFor([&] { return visible(u"startStop"_s) != nullptr; }));
        if (verb == u"stop"_s) {
            tap(u"startStop"_s);
            QVERIFY(waitFor([&] { return textOf(u"startStop"_s) == u"Stop"_s; }));
            QVERIFY(idle());
        }
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/providers/Ollama/"_s + verb}, {u"status"_s, status}}}});
        tap(u"startStop"_s);
        QVERIFY(shown(u"actionError"_s));
        QCOMPARE(prop(u"actionError"_s, "title"), words);
    }

    void a_shared_key_is_replaced_for_this_provider_only_by_default()
    {
        for (const QSize size : sizes()) {
            share();
            m_win->setProperty("activePage", u"cloud"_s);
            m_win->resize(size);
            QVERIFY(waitFor([&] { return m_win->width() == size.width(); }));
            QMetaObject::invokeMethod(engine(), "refresh");
            QVERIFY(waitFor([&] { return engine()->property("count").toInt() == 7; }));
            const QString before = secretSha(u"provider-DeepSeek-key"_s);
            provider(u"DeepSeek"_s);
            tap(u"replaceKey"_s);
            type(u"editField"_s, KEY);
            grab(u"shared-key"_s);
            tap(u"editAccept"_s);
            QVERIFY(gone(u"editField"_s));
            QVERIFY(idle());
            QVERIFY2(secretSha(u"provider-DeepSeek-key"_s) == before, "the key Twin uses was written over");
            const QString own = serverRow(u"DeepSeek"_s).value(u"api_key_secret"_s).toString();
            QCOMPARE(own, u"provider-DeepSeek-key-2"_s);
            QCOMPARE(serverRow(u"Twin"_s).value(u"api_key_secret"_s).toString(), u"provider-DeepSeek-key"_s);
        }
    }

    void a_shared_key_can_be_replaced_for_all_who_use_it()
    {
        share();
        m_win->setProperty("activePage", u"cloud"_s);
        QMetaObject::invokeMethod(engine(), "refresh");
        QVERIFY(waitFor([&] { return engine()->property("count").toInt() == 7; }));
        const QString before = secretSha(u"provider-DeepSeek-key"_s);
        provider(u"DeepSeek"_s);
        tap(u"replaceKey"_s);
        type(u"editField"_s, KEY);
        tap(u"keyEveryone"_s);
        tap(u"editAccept"_s);
        QVERIFY(gone(u"editField"_s));
        QVERIFY(idle());
        QVERIFY(secretSha(u"provider-DeepSeek-key"_s) != before);
        QCOMPARE(serverRow(u"DeepSeek"_s).value(u"api_key_secret"_s).toString(), u"provider-DeepSeek-key"_s);
    }

    void a_sharer_the_list_did_not_show_is_still_spared()
    {
        share(); // added behind the app's back, after its list was read
        const QString before = secretSha(u"provider-DeepSeek-key"_s);
        QMetaObject::invokeMethod(engine(), "replaceKey", Q_ARG(QString, u"DeepSeek"_s), Q_ARG(QString, KEY));
        QVERIFY(idle());
        QVERIFY2(secretSha(u"provider-DeepSeek-key"_s) == before, "the key Twin uses was written over");
    }
};

QTEST_MAIN(TstModelsFixes)
#include "tst_models_fixes.moc"
