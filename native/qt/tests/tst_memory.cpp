// SPDX-License-Identifier: AGPL-3.0-or-later
// The Memory wrappers against the fake controller, and what a member is refused.
#include <QJsonArray>
#include <QSignalSpy>
#include <QtTest>

#include "fakecontroller.h"
#include "taosqt/api.h"
#include "taosqt/client.h"

using namespace Qt::StringLiterals;
using namespace Taos;

namespace {
Result waitFor(Reply *r)
{
    QSignalSpy spy(r, &Reply::finished);
    if (!spy.wait(8000))
        return Result{QJsonValue(), Error(Error::Internal, u"test timeout"_s)};
    return qvariant_cast<Result>(spy.first().first());
}
} // namespace

class TstMemory : public QObject
{
    Q_OBJECT
    FakeController fake;

private Q_SLOTS:
    void initTestCase() { QVERIFY2(fake.ok(), "python3 fake controller did not start"); }
    void init() { fake.reset(); }

    void readsAndChanges()
    {
        Client c(fastOptions(fake.url()));
        QVERIFY(waitFor(c.call(u"auth.login"_s, {{u"username"_s, u"alex"_s}, {u"password"_s, FAKE_PASSWORD}})).ok());
        const Memory m(&c);
        QVERIFY(waitFor(m.stats()).value.toObject().value(u"kg"_s).isObject());
        QVERIFY(waitFor(m.search(u"backup"_s)).value.toArray().size() == 1);
        QVERIFY(waitFor(m.session(41)).value.toObject().value(u"archive_lines"_s).toArray().size() == 3);
        QVERIFY(waitFor(m.setModel(u"qwen3:4b"_s)).ok());
        QVERIFY(waitFor(m.setModel(QString())).ok());
        QVERIFY(waitFor(m.setSettings({{u"crystallize_enabled"_s, false}})).ok());
        QVERIFY(waitFor(m.setAgentConfig(u"mira"_s, {{u"strategy"_s, u"fast"_s}})).ok());

        fake.config({{u"member"_s, true}});
        QCOMPARE(waitFor(m.stats()).error.kind(), Error::Forbidden);
        QCOMPARE(waitFor(m.setAgentConfig(u"mira"_s, {})).error.kind(), Error::Forbidden);
        QCOMPARE(waitFor(m.setSettings({})).error.kind(), Error::Forbidden);
        QVERIFY(waitFor(m.catalogStats()).ok());
    }
};

QTEST_GUILESS_MAIN(TstMemory)
#include "tst_memory.moc"
