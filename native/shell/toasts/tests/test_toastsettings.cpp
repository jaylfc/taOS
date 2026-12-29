// SPDX-License-Identifier: AGPL-3.0-or-later
// notifications.json and the CLI over it: defaults, validation, unknown keys kept, a running reader follows the file.
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "toastcli.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

class TestToastSettings : public QObject
{
    Q_OBJECT
    QTemporaryDir m_dir;
    QString path(const char *n) const { return m_dir.path() + u"/"_s + QString::fromLatin1(n) + u".json"_s; }
    static QJsonObject read(const QString &p)
    {
        QFile f(p);
        return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).object() : QJsonObject();
    }

private Q_SLOTS:
    void defaults_without_a_file()
    {
        ToastSettings s(path("none"), false);
        QCOMPARE(s.position(), u"top-right"_s);
        QCOMPARE(s.timeout(), 6);
        QCOMPARE(s.maxVisible(), 4);
        QCOMPARE(s.dnd(), false);
        QVERIFY(s.muted().isEmpty());
        QCOMPARE(s.outputs(), u"primary"_s);
    }
    void set_validates_and_keeps_unknown_keys()
    {
        const QString p = path("v");
        QFile f(p);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(R"({"future": {"x": 1}, "timeout": 9})");
        f.close();
        ToastSettings s(p, false);
        QCOMPARE(s.timeout(), 9);
        QVERIFY(s.set(u"position"_s, u"bottom-left"_s));
        QVERIFY(s.set(u"timeout"_s, 12));
        QVERIFY(s.set(u"maxVisible"_s, 2));
        QVERIFY(s.set(u"dnd"_s, true));
        QVERIFY(s.set(u"outputs"_s, u"all"_s));
        QVERIFY(!s.set(u"position"_s, u"middle"_s));
        QVERIFY(!s.errorText().isEmpty());
        QVERIFY(!s.set(u"timeout"_s, 1));
        QVERIFY(!s.set(u"timeout"_s, 61));
        QVERIFY(!s.set(u"maxVisible"_s, 0));
        QVERIFY(!s.set(u"maxVisible"_s, 9));
        QVERIFY(!s.set(u"nonsense"_s, 1));
        const QJsonObject o = read(p);
        QCOMPARE(o[u"position"_s].toString(), u"bottom-left"_s);
        QCOMPARE(o[u"timeout"_s].toInt(), 12);
        QCOMPARE(o[u"maxVisible"_s].toInt(), 2);
        QCOMPARE(o[u"dnd"_s].toBool(), true);
        QCOMPARE(o[u"outputs"_s].toString(), u"all"_s);
        QCOMPARE(o[u"future"_s].toObject()[u"x"_s].toInt(), 1); // never lost
    }
    void a_broken_file_reads_as_defaults_and_says_so()
    {
        const QString p = path("broken");
        QFile f(p);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("{not json");
        f.close();
        ToastSettings s(p, false);
        QCOMPARE(s.timeout(), 6);
        QVERIFY(!s.errorText().isEmpty());
        // out-of-range values in the file fall back to the default too
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(R"({"timeout": 900, "maxVisible": -3, "position": "nowhere"})");
        f.close();
        s.reload();
        QCOMPARE(s.timeout(), 6);
        QCOMPARE(s.maxVisible(), 4);
        QCOMPARE(s.position(), u"top-right"_s);
    }
    void mute_and_known_apps()
    {
        ToastSettings s(path("apps"), false);
        QVERIFY(s.noteApp(u"org.example.mail"_s, u"Mail"_s));
        QVERIFY(s.noteApp(u"slack"_s, u"Slack"_s));
        QVERIFY(s.setMuted(u"slack"_s, true));
        QVERIFY(s.isMuted(u"slack"_s));
        QVERIFY(!s.isMuted(u"org.example.mail"_s));
        const QVariantList apps = s.apps();
        QCOMPARE(apps.size(), 2);
        QCOMPARE(apps[0].toMap()[u"name"_s].toString(), u"Mail"_s); // sorted by name
        QCOMPARE(apps[1].toMap()[u"muted"_s].toBool(), true);
        QVERIFY(s.setMuted(u"slack"_s, false));
        QVERIFY(s.muted().isEmpty());
    }
    void a_running_reader_follows_the_file()
    {
        const QString p = path("live");
        ToastSettings writer(p, false);
        ToastSettings reader(p, true);
        QSignalSpy spy(&reader, &ToastSettings::changed);
        QVERIFY(writer.set(u"dnd"_s, true));
        QTRY_VERIFY_WITH_TIMEOUT(reader.dnd(), 3000);
        QVERIFY(spy.size() >= 1);
    }
    void cli_get_set_mute_dnd()
    {
        const QString p = path("cli");
        QString out, err;
        QCOMPARE(ToastCli::run({u"set"_s, u"timeout"_s, u"10"_s}, p, &out, &err), 0);
        QCOMPARE(ToastCli::run({u"get"_s, u"timeout"_s}, p, &out, &err), 0);
        QCOMPARE(out.trimmed(), u"10"_s);
        out.clear();
        QCOMPARE(ToastCli::run({u"dnd"_s, u"on"_s}, p, &out, &err), 0);
        QCOMPARE(ToastCli::run({u"mute"_s, u"slack"_s}, p, &out, &err), 0);
        ToastSettings s(p, false);
        QCOMPARE(s.timeout(), 10);
        QVERIFY(s.dnd());
        QVERIFY(s.isMuted(u"slack"_s));
        QCOMPARE(ToastCli::run({u"unmute"_s, u"slack"_s}, p, &out, &err), 0);
        QCOMPARE(ToastCli::run({u"dnd"_s, u"off"_s}, p, &out, &err), 0);
        s.reload();
        QVERIFY(!s.dnd());
        QVERIFY(!s.isMuted(u"slack"_s));
        err.clear();
        QCOMPARE(ToastCli::run({u"set"_s, u"position"_s, u"middle"_s}, p, &out, &err), 1);
        QVERIFY(!err.isEmpty());
        QCOMPARE(ToastCli::run({u"frobnicate"_s}, p, &out, &err), 2);
        QVERIFY(ToastCli::isCommand(u"get"_s));
        QVERIFY(!ToastCli::isCommand(u"run"_s));
    }
};

QTEST_MAIN(TestToastSettings)
#include "test_toastsettings.moc"
