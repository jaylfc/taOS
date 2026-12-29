// SPDX-License-Identifier: AGPL-3.0-or-later
// Brightness against a fake runner: nothing here starts a program or touches a screen.
#include <QDir>
#include <QTemporaryDir>
#include <QtTest>

#include "brightness.h"

using namespace Qt::StringLiterals;

namespace {
// Records every command; the test answers when it chooses, as a slow screen would.
struct FakeRunner {
    struct Call { QString line; Brightness::Done done; };
    QList<Call> calls;
    Brightness::Run run() {
        return [this](const QString &p, const QStringList &a, const Brightness::Done &d) {
            calls << Call{p + u' ' + a.join(u' '), d};
        };
    }
    QString answer(bool ok, const QByteArray &out = {}) {
        if (calls.isEmpty()) return QStringLiteral("<no call>");
        const Call c = calls.takeFirst();
        c.done(ok, out);
        return c.line;
    }
};

// As kscreen-doctor -o prints it (Plasma 6.3), colour codes included.
QByteArray outputs(const char *first, const char *second) {
    auto one = [](int id, const char *name, const char *brightness) {
        return QByteArray("\x1b[01;32mOutput: \x1b[0;0m") + QByteArray::number(id) + " " + name + " uuid\n"
               "\t\x1b[01;32menabled\x1b[0;0m\n\t\x1b[01;33mBrightness control: \x1b[0;0m" + brightness + "\n";
    };
    return one(1, "eDP-1", first) + one(2, "HDMI-A-1", second);
}
const char *kNo = "unsupported";
}   // namespace

class BrightnessTest : public QObject {
    Q_OBJECT
private slots:
    void unavailableUntilAScreenSaysItCan() {
        QTemporaryDir empty;
        FakeRunner f;
        Brightness b(f.run(), empty.path());
        QVERIFY(!b.available());
        b.refresh();
        QCOMPARE(f.calls.size(), 1);   // asked, and refresh() came back without an answer
        QVERIFY(!b.available());
        f.answer(true, outputs(kNo, "supported, set to 73% and dimming to 100%"));
        QVERIFY(b.available());
        QCOMPARE(b.percent(), 73);
        QCOMPARE(b.output(), QStringLiteral("HDMI-A-1"));
    }
    void theScreenInFrontWinsWhenItCan() {
        QTemporaryDir empty;
        FakeRunner f;
        Brightness b(f.run(), empty.path());
        b.refresh(QStringLiteral("HDMI-A-1"));
        f.answer(true, outputs("supported, set to 40% and dimming to 100%", "supported, set to 90% and dimming to 100%"));
        QCOMPARE(b.output(), QStringLiteral("HDMI-A-1"));
        QCOMPARE(b.percent(), 90);
    }
    void noScreenAndNoBacklightStaysUnavailable() {
        QTemporaryDir empty;
        FakeRunner f;
        Brightness b(f.run(), empty.path());
        b.refresh();
        f.answer(true, outputs(kNo, kNo));
        QVERIFY(!b.available());
        QVERIFY(f.calls.isEmpty());
        b.setPercent(50);
        QVERIFY(f.calls.isEmpty());   // nothing is written to a screen that cannot
    }
    void dragKeepsOnlyTheNewestValue() {
        QTemporaryDir empty;
        FakeRunner f;
        Brightness b(f.run(), empty.path());
        b.refresh();
        f.answer(true, outputs("supported, set to 50% and dimming to 100%", kNo));
        b.setPercent(60);
        b.setPercent(61);
        b.setPercent(0);
        QCOMPARE(b.percent(), Brightness::kMin);
        QCOMPARE(f.calls.size(), 1);
        QCOMPARE(f.answer(true), QStringLiteral("kscreen-doctor output.eDP-1.brightness.60"));
        QCOMPARE(f.answer(true), QStringLiteral("kscreen-doctor output.eDP-1.brightness.5"));
        QVERIFY(f.calls.isEmpty());
    }
    void anOlderReadDoesNotUndoAWrite() {
        QTemporaryDir empty;
        FakeRunner f;
        Brightness b(f.run(), empty.path());
        b.refresh();
        f.answer(true, outputs("supported, set to 50% and dimming to 100%", kNo));
        b.refresh();
        b.setPercent(80);
        f.answer(true, outputs("supported, set to 50% and dimming to 100%", kNo));
        QCOMPARE(b.percent(), 80);
    }
    void aRefusedWriteSaysSoAndReadsTheTruthBack() {
        QTemporaryDir empty;
        FakeRunner f;
        Brightness b(f.run(), empty.path());
        b.refresh();
        f.answer(true, outputs("supported, set to 50% and dimming to 100%", kNo));
        b.setPercent(80);
        f.answer(false);
        QVERIFY(!b.errorText().isEmpty());
        f.answer(true, outputs("supported, set to 50% and dimming to 100%", kNo));
        QCOMPARE(b.percent(), 50);
    }
    void childProgramsDoNotInheritTheShellsSurfaceSetting() {
        qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
        QObject owner;
        QByteArray seen;
        Brightness::processRunner(&owner)(u"sh"_s, {u"-c"_s, u"echo ${QT_WAYLAND_SHELL_INTEGRATION:-clean}"_s},
                                          [&](bool, const QByteArray &out) { seen = out.trimmed(); });
        QTRY_COMPARE(seen, QByteArray("clean"));
        qunsetenv("QT_WAYLAND_SHELL_INTEGRATION");
    }
    void backlightWhenTheCompositorHasNone() {
        QTemporaryDir sys;
        QVERIFY(QDir(sys.path()).mkpath(QStringLiteral("intel_backlight")));
        FakeRunner f;
        Brightness b(f.run(), sys.path());
        b.refresh();
        f.answer(false);   // no kscreen-doctor here
        const QString dir = sys.path() + QStringLiteral("/intel_backlight/");
        QCOMPARE(f.answer(true, "1000\n250\n"), QStringLiteral("cat ") + dir + QStringLiteral("max_brightness ") + dir + QStringLiteral("brightness"));
        QVERIFY(b.available());
        QCOMPARE(b.percent(), 25);
        b.setPercent(50);
        QCOMPARE(f.answer(true), QStringLiteral("busctl call org.freedesktop.login1 /org/freedesktop/login1/session/auto "
                                                 "org.freedesktop.login1.Session SetBrightness ssu backlight intel_backlight 500"));
    }
};

QTEST_GUILESS_MAIN(BrightnessTest)
#include "test_brightness.moc"
