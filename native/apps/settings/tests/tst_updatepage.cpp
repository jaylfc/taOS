// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDateTime>
#include <QSignalSpy>
#include <QTest>

#include "fakeupdate.h"

class TstUpdatePage : public QObject {
    Q_OBJECT
    QString asked(const Rig &rig)
    {
        QFile f(rig.path("asked"));
        return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
    }
private slots:
    void without_the_program_it_says_so()
    {
        Rig rig;
        rig.ctx->updates()->refresh();
        QCOMPARE(rig.ctx->updates()->view(), QStringLiteral("missing"));
    }
    void every_check_answer_has_its_own_view_and_only_an_offer_can_be_installed()
    {
        Rig rig;
        FakeUpdate::install(rig);
        FakeUpdate::status(rig, FakeUpdate::installed(nullptr, false));
        auto *up = rig.ctx->updates();
        const QList<QPair<QString, QString>> cases = {{QStringLiteral("up-to-date"), QStringLiteral("uptodate")},
            {QStringLiteral("offline"), QStringLiteral("offline")}, {QStringLiteral("unverified"), QStringLiteral("unverified")},
            {QStringLiteral("error"), QStringLiteral("error")}};
        for (const auto &c : cases) {
            FakeUpdate::check(rig, {{"state", c.first}, {"message", "because"}});
            up->refresh();
            QTRY_COMPARE(up->view(), c.second);
            up->install();
        }
        QCOMPARE(asked(rig), QString());
    }
    void update_asks_for_exactly_the_offered_commit_and_follows_it_to_the_end()
    {
        Rig rig;
        FakeUpdate::install(rig);
        FakeUpdate::status(rig, FakeUpdate::installed("1234567", false));
        FakeUpdate::check(rig, FakeUpdate::offer());
        auto *up = rig.ctx->updates();
        up->refresh();
        QTRY_COMPARE(up->view(), QStringLiteral("available"));
        QCOMPARE(up->changes().size(), 2);
        QVERIFY(up->offerText().contains(QStringLiteral("aaaaaaa")));
        // what the last run left behind is not this run's answer
        QJsonObject stale = FakeUpdate::installed("1234567", false);
        QJsonObject old = FakeUpdate::progress("done", "", 100, "Update installed.");
        old.insert(QStringLiteral("time"), 1000.0);
        stale.insert(QStringLiteral("progress"), old);
        FakeUpdate::status(rig, stale);
        up->install();
        QTest::qWait(300);
        QCOMPARE(up->view(), QStringLiteral("working"));
        QCOMPARE(asked(rig), QStringLiteral("install %1\n").arg(QString(40, u'a')));
        QJsonObject busy = stale;
        busy.insert(QStringLiteral("progress"), FakeUpdate::progress("working", "download", 10));
        FakeUpdate::status(rig, busy);
        QTRY_COMPARE(up->percent(), 10);
        QJsonObject done = FakeUpdate::installed("aaaaaaa", true);
        done.insert(QStringLiteral("progress"), FakeUpdate::progress("done", "", 100, "Update installed."));
        FakeUpdate::check(rig, {{"state", "up-to-date"}, {"message", ""}});
        FakeUpdate::status(rig, done);
        QTRY_COMPARE(up->view(), QStringLiteral("uptodate"));
        QCOMPARE(up->outcome(), QStringLiteral("done"));
        QCOMPARE(up->installed(), QStringLiteral("aaaaaaa"));
        QVERIFY(up->canGoBack());
        up->goBack();
        QTRY_VERIFY(asked(rig).endsWith(QStringLiteral("back\n")));
    }
    void a_refusal_says_nothing_was_changed()
    {
        Rig rig;
        FakeUpdate::install(rig);
        FakeUpdate::status(rig, FakeUpdate::installed("1234567", false));
        FakeUpdate::check(rig, FakeUpdate::offer());
        FakeUpdate::write(rig.path("code"), "126");
        auto *up = rig.ctx->updates();
        up->refresh();
        QTRY_COMPARE(up->view(), QStringLiteral("available"));
        up->install();
        QTRY_COMPARE(up->outcome(), QStringLiteral("failed"));
        QVERIFY(up->outcomeText().contains(QStringLiteral("nothing was changed")));
    }
};

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    TstUpdatePage t;
    return QTest::qExec(&t, argc, argv);
}
#include "tst_updatepage.moc"
