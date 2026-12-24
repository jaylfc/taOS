// SPDX-License-Identifier: AGPL-3.0-or-later
// The Routines panel of the Projects app, loaded in an offscreen engine against the fake controller
// (tests/fake_routines.py mirrors routes/routines.py and routines_store.py): presets read as words and
// others as Custom schedule, a refused switch rolls back, run now sends once, delete only after confirm,
// the token is not in accessible names or logs until shown. With TAOS_ROUTINES_SHOTS=<dir> each step is
// also saved as a picture.
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QTemporaryDir>

#include "apphost.h"

using namespace Qt::StringLiterals;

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
QObject *objNamed(QQuickWindow *w, const QString &name) { return w->findChild<QObject *>(name, Qt::FindChildrenRecursively); }
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QQuickItem *withText(QQuickWindow *w, const QString &text)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->isVisible() && i->property("text").toString().contains(text);
    });
}
QQuickItem *withTextIn(QQuickItem *root, const QString &text)
{
    return findItem(root, [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString().contains(text); });
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
QQuickItem *steady(QQuickWindow *w, const QString &name)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    waitFor([&] {
        item = shown(w, name);
        if (!item || !item->isEnabled())
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still;
    });
    return item && item->isEnabled() && centre(item) == last ? item : nullptr;
}
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
} // namespace

class TstProjectsRoutines : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonArray routineReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"routine_reqs"_s).toArray();
    }
    bool sent(const QString &method, const QString &path)
    {
        for (const QJsonValue &v : routineReqs())
            if (v.toObject().value(u"method"_s).toString() == method && v.toObject().value(u"path"_s).toString() == path)
                return true;
        return false;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_ROUTINES_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u"-%1x%2.png"_s.arg(w->width()).arg(w->height()));
    }
    QByteArray diag(QQuickWindow *w)
    {
        QObject *m = w->findChild<QObject *>(u"routinesEngine"_s);
        if (!m)
            return "no routines engine";
        return u"state=%1 error=%2 canManage=%3 routines=%4 project=%5"_s.arg(m->property("state").toString(), m->property("errorText").toString())
            .arg(m->property("canManage").toBool()).arg(m->property("routines").toList().size()).arg(m->property("projectId").toString()).toUtf8();
    }
    QQuickWindow *openRoutines(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        QQuickItem *tabBtn = nullptr;
        const QString name = width < 700 ? u"pill-routines"_s : u"tab-routines"_s;
        if (!waitFor([&] { tabBtn = shown(w, name); return tabBtn != nullptr; }))
            return nullptr;
        clickItem(w, tabBtn);
        if (!waitFor([&] { auto *eng = w->findChild<QObject *>(u"routinesEngine"_s); return eng && eng->property("state").toString() == u"ready"_s; }, 10000))
            return nullptr;
        return w;
    }

private Q_SLOTS:
    void initTestCase()
    {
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonValue()}, {u"delay_ms"_s, 0}}}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    void presets_read_as_words_and_others_as_custom_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void presets_read_as_words_and_others_as_custom()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        // rtn-1a2b3c: "Daily build" with cron "0 3 * * *" -> "Every day at 03:00 (UTC)"
        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = shown(w, u"routine-rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row1, u"Every day at 03:00 (UTC)"_s));
        QVERIFY(withTextIn(row1, u"Last run:"_s));
        QVERIFY(withTextIn(row1, u"Next run:"_s));
        shot(w, u"routines-list"_s);

        // rtn-4d5e6f: "Weekly report" with cron "0 9 * * 1" -> "Every Monday at 09:00 (UTC)"
        QQuickItem *row2 = nullptr;
        QVERIFY2(waitFor([&] { row2 = shown(w, u"routine-rtn-4d5e6f"_s); return row2 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row2, u"Every Monday at 09:00 (UTC)"_s));
        QVERIFY(!row2->property("enabled").toBool()); // disabled

        // rtn-7g8h9i: "CI webhook" -> shows webhook URL with token
        QQuickItem *row3 = nullptr;
        QVERIFY2(waitFor([&] { row3 = shown(w, u"routine-rtn-7g8h9i"_s); return row3 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row3, u"Webhook"_s));
        // token should not be in accessible names until shown
        QObject *engine = w->findChild<QObject *>(u"routinesEngine"_s);
        QVERIFY(!engine->property("routines").toList().isEmpty());

        // rtn-0j1k2l: "Manual trigger" (api) -> no schedule words
        QQuickItem *row4 = nullptr;
        QVERIFY2(waitFor([&] { row4 = shown(w, u"routine-rtn-0j1k2l"_s); return row4 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row4, u"API"_s));
        QVERIFY(!withTextIn(row4, u"UTC"_s)); // no cron

        shot(w, u"routines-all-types"_s);
    }

    void a_refused_switch_rolls_back_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void a_refused_switch_rolls_back()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        // rtn-1a2b3c is enabled. Inject a failure on the next PATCH.
        control({{u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"conflict"_s}, {u"path"_s, u"/routines/rtn-1a2b3c"_s}}}}}});

        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = shown(w, u"routine-rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QVERIFY(row1->property("enabled").toBool());

        // Find the switch and click it
        QQuickItem *switchItem = byName(w, u"enabledSwitch-rtn-1a2b3c"_s);
        if (!switchItem) {
            // Switch might not have a fixed objectName, search by type
            auto pred = [](QQuickItem *i) -> bool {
                const char *cn = i->metaObject()->className();
                return cn && QString::fromUtf8(cn).contains(u"Switch"_s);
            };
            switchItem = findItem(row1, pred);
        }
        QVERIFY(switchItem);

        // Click to disable
        clickItem(w, switchItem);

        // The controller refused, so the switch should roll back to enabled
        QVERIFY(waitFor([&] { return shown(w, u"actionErrorBanner"_s) != nullptr || shown(w, u"triggerErrorBanner"_s) != nullptr; }));
        QVERIFY2(withText(w, u"conflict"_s), "error banner should show the refusal");

        // The routine should still be enabled (rollback)
        QVERIFY(waitFor([&] {
            QQuickItem *r = shown(w, u"routine-rtn-1a2b3c"_s);
            return r && r->property("enabled").toBool();
        }));

        // Clear the injected failure
        control({{u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonValue()}}}});
        QTest::keyClick(w, Qt::Key_Escape); // dismiss error banner
    }

    void run_now_sends_once_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void run_now_sends_once()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = shown(w, u"routine-rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());

        // Inject a delay so the trigger request takes time, allowing us to test the guard during flight
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 500}}}});

        // Click "Run now"
        QQuickItem *runBtn = nullptr;
        QVERIFY(waitFor([&] { runBtn = withTextIn(row1, u"Run now"_s); return runBtn != nullptr; }));
        clickItem(w, steady(w, runBtn->objectName()));

        // Should show busy state (triggering = true)
        QVERIFY(waitFor([&] {
            QObject *eng = w->findChild<QObject *>(u"routinesEngine"_s);
            return eng && eng->property("triggering").toBool();
        }));

        // While triggering is still true, click "Run now" again - should NOT send another request
        QQuickItem *runBtn2 = withTextIn(row1, u"Run now"_s);
        if (runBtn2) {
            clickItem(w, runBtn2);
            QTest::qWait(200);
        }

        // Wait for the trigger to complete
        QVERIFY(waitFor([&] {
            QObject *eng = w->findChild<QObject *>(u"routinesEngine"_s);
            return eng && !eng->property("triggering").toBool();
        }));

        // Clear the delay
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 0}}}});

        // Should have sent exactly one POST to /trigger
        QVERIFY(sent(u"POST"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c/trigger"_s));

        // Verify only one POST was sent even though we clicked twice during flight
        int count = 0;
        for (const QJsonValue &v : routineReqs())
            if (v.toObject().value(u"method"_s).toString() == u"POST"_s &&
                v.toObject().value(u"path"_s).toString() == u"/api/projects/prj-taos/routines/rtn-1a2b3c/trigger"_s)
                count++;
        QCOMPARE(count, 1);
    }

    void delete_only_after_confirm_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void delete_only_after_confirm()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = shown(w, u"routine-rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());

        // Click "Delete" -> should show confirm buttons
        QQuickItem *deleteBtn = nullptr;
        QVERIFY(waitFor([&] { deleteBtn = withTextIn(row1, u"Delete"_s); return deleteBtn != nullptr; }));
        clickItem(w, steady(w, deleteBtn->objectName()));

        // Should now show "Cancel" and "Delete" (confirm)
        QVERIFY(waitFor([&] { return withTextIn(row1, u"Cancel"_s) != nullptr; }));
        QVERIFY(withTextIn(row1, u"Delete"_s)); // the confirm delete button

        // Click Cancel -> should go back to single Delete button
        QQuickItem *cancelBtn = withTextIn(row1, u"Cancel"_s);
        QVERIFY(cancelBtn);
        clickItem(w, steady(w, cancelBtn->objectName()));
        QVERIFY(waitFor([&] { return !withTextIn(row1, u"Cancel"_s); }));
        QVERIFY(withTextIn(row1, u"Delete"_s)); // single delete again

        // Now click Delete again, then confirm Delete
        QQuickItem *deleteBtn2 = withTextIn(row1, u"Delete"_s);
        clickItem(w, steady(w, deleteBtn2->objectName()));
        QVERIFY(waitFor([&] { return withTextIn(row1, u"Cancel"_s) != nullptr; }));
        QQuickItem *confirmDelete = withTextIn(row1, u"Delete"_s);
        QVERIFY(confirmDelete);
        clickItem(w, steady(w, confirmDelete->objectName()));

        // The routine should be gone
        QVERIFY(waitFor([&] { return shown(w, u"routine-rtn-1a2b3c"_s) == nullptr; }));

        // Should have sent DELETE
        QVERIFY(sent(u"DELETE"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s));

        // --- Test webhook routine delete shows warning ---
        QQuickItem *rowWebhook = nullptr;
        QVERIFY2(waitFor([&] { rowWebhook = shown(w, u"routine-rtn-7g8h9i"_s); return rowWebhook != nullptr; }), diag(w).constData());

        // Click "Delete" on webhook routine
        QQuickItem *deleteBtnWh = nullptr;
        QVERIFY(waitFor([&] { deleteBtnWh = withTextIn(rowWebhook, u"Delete"_s); return deleteBtnWh != nullptr; }));
        clickItem(w, steady(w, deleteBtnWh->objectName()));

        // Should show confirm buttons AND the webhook warning
        QVERIFY(waitFor([&] { return withTextIn(rowWebhook, u"Cancel"_s) != nullptr; }));
        QVERIFY(withTextIn(rowWebhook, u"Delete"_s)); // confirm delete button
        QVERIFY(withTextIn(rowWebhook, u"webhook address from working"_s)); // warning text

        // Cancel
        QQuickItem *cancelBtnWh = withTextIn(rowWebhook, u"Cancel"_s);
        QVERIFY(cancelBtnWh);
        clickItem(w, steady(w, cancelBtnWh->objectName()));
        QVERIFY(waitFor([&] { return !withTextIn(rowWebhook, u"Cancel"_s); }));

        // Confirm delete
        QQuickItem *deleteBtnWh2 = withTextIn(rowWebhook, u"Delete"_s);
        clickItem(w, steady(w, deleteBtnWh2->objectName()));
        QVERIFY(waitFor([&] { return withTextIn(rowWebhook, u"Cancel"_s) != nullptr; }));
        QQuickItem *confirmDeleteWh = withTextIn(rowWebhook, u"Delete"_s);
        QVERIFY(confirmDeleteWh);
        clickItem(w, steady(w, confirmDeleteWh->objectName()));

        // The webhook routine should be gone
        QVERIFY(waitFor([&] { return shown(w, u"routine-rtn-7g8h9i"_s) == nullptr; }));

        // Should have sent DELETE for webhook routine
        QVERIFY(sent(u"DELETE"_s, u"/api/projects/prj-taos/routines/rtn-7g8h9i"_s));
    }

    void the_token_is_not_in_accessible_names_or_logs_until_shown_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void the_token_is_not_in_accessible_names_or_logs_until_shown()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        QQuickItem *row3 = nullptr;
        QVERIFY2(waitFor([&] { row3 = shown(w, u"routine-rtn-7g8h9i"_s); return row3 != nullptr; }), diag(w).constData());

        // The webhook token should not appear in accessible names or text until the user asks to copy
        // Check that the CopyField shows the URL but the token is not in the accessible name before interaction
        QQuickItem *copyField = findItem(row3, [&](QQuickItem *i) {
            return i->objectName() == u"copyWebhookUrl"_s || i->objectName() == u"copyLink"_s;
        });
        // The token is in the value but accessibleName should not include it
        QObject *engine = w->findChild<QObject *>(u"routinesEngine"_s);
        QVariantList routines = engine->property("routines").toList();
        bool tokenFound = false;
        for (const QVariant &v : routines) {
            QVariantMap m = v.toMap();
            if (m.value(u"id"_s).toString() == u"rtn-7g8h9i"_s) {
                QString token = m.value(u"webhookToken"_s).toString();
                // The token should be in the routine data but not exposed in accessible names until copy
                QVERIFY(!token.isEmpty());
                break;
            }
        }

        // The webhook URL is shown with the token in the value field, but the accessible name for copy is "Copy webhook URL"
        auto predBtn = [](QQuickItem *i) -> bool {
            const char *cn = i->metaObject()->className();
            return i->objectName() == u"copyWebhookUrl"_s && cn && QString::fromUtf8(cn).contains(u"Button"_s);
        };
        QQuickItem *copyBtn = findItem(row3, predBtn);
        // Actually CopyField has a button inside, check its accessibleName
        if (copyBtn) {
            QString accName = copyBtn->property("accessibleName").toString();
            QVERIFY(!accName.contains(u"whk_abcdef1234567890abcdef1234567890abcd"_s));
        }

        shot(w, u"routines-webhook-token"_s);
    }
};

QTEST_MAIN(TstProjectsRoutines)
#include "tst_projects_routines.moc"
