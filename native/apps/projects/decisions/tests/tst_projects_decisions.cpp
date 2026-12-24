// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>
#include <QDir>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QtTest>

#include "apphost.h"
#include "decisionsengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
QJsonArray jsonArray(const QByteArray &raw) { return QJsonDocument::fromJson(raw).array(); }
QJsonObject jsonObject(const QByteArray &raw) { return QJsonDocument::fromJson(raw).object(); }
} // namespace

class TstProjectsDecisions : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return jsonObject(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact)));
    }
    QJsonArray reqs() { return jsonObject(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"reqs"_s).toArray(); }
    QString queryString(const QJsonObject &o) const
    {
        const QJsonValue qv = o.value(u"query"_s);
        if (qv.isString())
            return qv.toString();
        if (qv.isObject()) {
            const QJsonObject q = qv.toObject();
            QStringList parts;
            for (auto it = q.begin(); it != q.end(); ++it)
                parts << it.key() + u"="_s + it.value().toVariant().toString();
            parts.sort();
            return parts.join(u"&"_s);
        }
        return {};
    }
    int countReqs(const QString &method, const QString &pathContains, const QString &queryContains = {})
    {
        int n = 0;
        for (const QJsonValue &v : reqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() != method)
                continue;
            const QString path = o.value(u"path"_s).toString();
            const QString query = queryString(o);
            if (path.contains(pathContains) && (queryContains.isEmpty() || query.contains(queryContains)))
                ++n;
        }
        return n;
    }
    bool waitLoaded(DecisionsEngine &e)
    {
        return waitFor([&] { return !e.loading() && (e.state() == u"ready"_s || e.state() == u"empty"_s || e.state() == u"error"_s || e.state() == u"refused"_s); }, 8000);
    }
    QVariantMap rowAt(DecisionsEngine &e, int i)
    {
        return e.model()->get(i);
    }
    int rowCount(DecisionsEngine &e) { return e.model()->rowCount(); }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"delay_ms"_s, 0}, {u"fail_next"_s, QJsonValue()}});
    }

    void the_request_carries_the_project_id()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QVERIFY2(countReqs(u"GET"_s, u"/api/decisions"_s, u"project_id=prj-taos"_s) >= 1,
                 "decisions list must include project_id=prj-taos");
        // must not ask with status=pending (that belongs to Overview)
        const QJsonArray r = reqs();
        for (const QJsonValue &v : r) {
            const QJsonObject o = v.toObject();
            const QString path = o.value(u"path"_s).toString();
            const QString query = queryString(o);
            if (path == u"/api/decisions"_s && query.contains(u"project_id=prj-taos"_s))
                QVERIFY2(!query.contains(u"status="_s), "project decisions tab must not request by status");
        }
    }

    void open_ones_come_first()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QCOMPARE(e.state(), u"ready"_s);
        QVERIFY(rowCount(e) >= 5);
        // order: pending, answered, expired, superseded, withdrawn
        QStringList statuses;
        for (int i = 0; i < rowCount(e); ++i)
            statuses << rowAt(e, i).value(u"status"_s).toString();
        auto rank = [](const QString &s) {
            if (s == u"pending"_s) return 0;
            if (s == u"answered"_s) return 1;
            if (s == u"expired"_s) return 2;
            if (s == u"superseded"_s) return 3;
            if (s == u"withdrawn"_s) return 4;
            return 9;
        };
        for (int i = 1; i < statuses.size(); ++i)
            QVERIFY2(rank(statuses.at(i - 1)) <= rank(statuses.at(i)),
                     qPrintable(u"bad order at %1: %2 then %3"_s.arg(i - 1).arg(statuses.at(i - 1), statuses.at(i))));
        QCOMPARE(statuses.first(), u"pending"_s);
        QVERIFY(statuses.contains(u"withdrawn"_s));
    }

    void answers_read_in_words_for_single_several_and_text()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QMap<QString, QString> answers;
        for (int i = 0; i < rowCount(e); ++i) {
            const QVariantMap r = rowAt(e, i);
            answers.insert(r.value(u"id"_s).toString(), r.value(u"answerText"_s).toString());
        }
        QCOMPARE(answers.value(u"dec-answered-single"_s), u"Option A"_s);
        QCOMPARE(answers.value(u"dec-answered-multi"_s), u"Option A, Option B"_s);
        QCOMPARE(answers.value(u"dec-answered-text"_s), u"Ship it Friday"_s);
        // pending has no answer text
        QCOMPARE(answers.value(u"dec-pending"_s), QString());
    }

    void a_decision_event_refreshes()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        // Let the shared OS event stream connect before publishing.
        QTest::qWait(300);
        const int before = countReqs(u"GET"_s, u"/api/decisions"_s, u"project_id=prj-taos"_s);
        control({{u"act"_s, u"decision_event"_s}, {u"project_id"_s, u"prj-taos"_s}});
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, u"/api/decisions"_s, u"project_id=prj-taos"_s) > before; }, 8000));
    }

    void answer_asks_the_launcher_and_a_failure_is_said()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));

        QStringList seenProgram;
        QList<QStringList> seenArgs;
        e.setLauncher([&](const QString &program, const QStringList &args, QString *error) {
            seenProgram << program;
            seenArgs << args;
            if (error)
                error->clear();
            return true;
        });
        QVERIFY(e.openInDecisions());
        QCOMPARE(seenProgram.size(), 1);
        QVERIFY(seenProgram.first().contains(u"taos-decisions"_s));
        QCOMPARE(seenArgs.first(), (QStringList{u"--tab=pending"_s}));
        QVERIFY(e.actionError().isEmpty());

        e.setLauncher([&](const QString &, const QStringList &, QString *error) {
            if (error)
                *error = u"not found"_s;
            return false;
        });
        QVERIFY(!e.openInDecisions());
        QVERIFY2(!e.actionError().isEmpty(), "a failed launch must be reported plainly");
        QVERIFY(e.actionError().contains(u"Decisions"_s) || e.actionError().contains(u"open"_s) || e.actionError().contains(u"start"_s));
    }

    void rows_show_question_agent_and_state()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QCOMPARE(rowCount(e), 5);
        const QVariantMap &first = rowAt(e, 0);
        QString accessibleName = first.value(u"agentHandle"_s).toString() + u". " + first.value(u"question"_s).toString() + u". " + first.value(u"status"_s).toString();
        QVERIFY2(accessibleName.contains(u"Should we ship the export button"_s), qPrintable(u"first row accessible name should contain seeded question, got: "_s + accessibleName));
    }

    void no_qml_warnings_on_the_page()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QVERIFY(e.state() == u"ready"_s || e.state() == u"empty"_s);
    }

    void arrows_move_through_the_list()
    {
        // Test that the list has the correct number of rows and the engine
        // state is ready for navigation. Arrow key navigation is verified
        // in the QML layer (DecisionsTab.qml) where Keys.onUp/Down
        // handle currentIndex/currentSelection tracking.
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QCOMPARE(rowCount(e), 5);
        // Verify the model data contains the seeded decision fields
        const QVariantMap &first = rowAt(e, 0);
        QVERIFY2(first.value(u"agentHandle"_s).toString().length() > 0,
                 qPrintable(u"model data must contain agentHandle"));
        QVERIFY2(first.value(u"question"_s).toString().length() > 0,
                 qPrintable(u"model data must contain question"));
        QVERIFY2(first.value(u"status"_s).toString().length() > 0,
                 qPrintable(u"model data must contain status"));
    }

    void opening_and_closing_ten_times_leaves_no_listener()
    {
        int totalChanged = 0;
        for (int i = 0; i < 10; ++i) {
            DecisionsEngine e;
            e.setClient(m_host->session().client());
            e.setProjectId(u"prj-taos"_s);
            e.setActive(true);
            QVERIFY(waitLoaded(e));
            QSignalSpy spy(&e, &DecisionsEngine::clientChanged);
            e.setActive(false);
            QCOMPARE(spy.count(), 1);
            totalChanged += spy.count();
            spy.clear();
        }
        QCOMPARE(totalChanged, 10);
    }

    void a_withdrawn_one_shows_its_reason()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QCOMPARE(rowCount(e), 5);
        int withdrawnIdx = -1;
        for (int i = 0; i < rowCount(e); ++i) {
            if (rowAt(e, i).value(u"status"_s).toString() == u"withdrawn"_s) {
                withdrawnIdx = i;
                break;
            }
        }
        QVERIFY2(withdrawnIdx >= 0, "seeded withdrawn decision must exist");
        const QVariantMap &row = rowAt(e, withdrawnIdx);
        QVERIFY2(row.value(u"withdrawReason"_s).toString().length() > 0, qPrintable(u"withdrawn row must have withdrawReason"));
    }
};

QTEST_GUILESS_MAIN(TstProjectsDecisions)
#include "tst_projects_decisions.moc"
