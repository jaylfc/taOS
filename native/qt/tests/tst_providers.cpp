// SPDX-License-Identifier: AGPL-3.0-or-later
// The Providers and Secrets wrappers against the fake controller. Failure
// messages are fixed sentences so that a failing run never prints the key.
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
const QString kKey = u"sk-test-NOT-A-KEY-qt-9d10"_s;
} // namespace

class TstProviders : public QObject
{
    Q_OBJECT
    FakeController fake;

private Q_SLOTS:
    void initTestCase() { QVERIFY2(fake.ok(), "python3 fake controller did not start"); }
    void init() { fake.reset(); }

    void addChangeAndRemove()
    {
        Client c(fastOptions(fake.url()));
        QVERIFY(waitFor(c.call(u"auth.login"_s, {{u"username"_s, u"alex"_s}, {u"password"_s, FAKE_PASSWORD}})).ok());
        const Providers p(&c);
        const Secrets s(&c);
        QVERIFY(waitFor(p.types()).value.toObject().contains(u"cloud"_s));
        QVERIFY(waitFor(s.create(u"k"_s, kKey, u"test"_s)).ok());
        QVERIFY(waitFor(s.replace(u"k"_s, kKey)).ok());
        QVERIFY(waitFor(p.add({{u"name"_s, u"n"_s}, {u"type"_s, u"openrouter"_s}, {u"api_key_secret"_s, u"k"_s}})).ok());
        QVERIFY(waitFor(p.patch(u"n"_s, {{u"enabled"_s, false}})).ok());
        QVERIFY(waitFor(p.stop(u"n"_s)).ok());
        QVERIFY(waitFor(p.start(u"n"_s)).ok());
        QVERIFY(waitFor(p.test(u"ollama"_s, u"http://localhost:11434"_s)).value.toObject().value(u"reachable"_s).toBool());
        QVERIFY(waitFor(p.list()).value.toArray().size() > 1);
        QVERIFY(waitFor(p.remove(u"n"_s)).ok());
        QVERIFY(waitFor(s.remove(u"k"_s)).ok());

        fake.config({{u"echo_secret"_s, u"raw_text"_s}});
        const Result bad = waitFor(s.create(u"k"_s, kKey));
        QVERIFY(!bad.ok());
        QVERIFY2(!bad.error.message().contains(kKey) && !bad.error.userMessage().contains(kKey),
                 "the key came back in an error");
    }
};

QTEST_GUILESS_MAIN(TstProviders)
#include "tst_providers.moc"
