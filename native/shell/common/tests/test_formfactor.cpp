// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QScreen>
#include <QWindow>
#include <QtTest>

#include "formfactor.h"

// FormFactor: one instance per window, every property NOTIFYs changed. Size
// class from logical width in dp (compact < 600, regular 600-1023, expanded
// >= 1024), inputType, orientation, safeAreas, surface (a phone by its shorter side), overridable with TAOS_FORM_FACTOR.
class TestFormFactor : public QObject {
    Q_OBJECT
private slots:
    void sizeClassFromWidth() {
        FormFactor ff(QSize(400, 900), 1, FormFactor::Touch);
        QCOMPARE(ff.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(ff.surface(), QStringLiteral("phone"));

        ff.setSize(QSize(700, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("regular"));
        QCOMPARE(ff.surface(), QStringLiteral("tablet"));

        ff.setSize(QSize(1440, 1100));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
    }
    // Turning a phone round must not make it a tablet, and the override must report what the real output does.
    void aPhoneOnItsSideIsStillAPhone() {
        for (const QSize &portrait : {QSize(390, 844), QSize(412, 915), QSize(500, 1100)}) {
            FormFactor ff(portrait, 1, FormFactor::Touch);
            QCOMPARE(ff.surface(), QStringLiteral("phone"));
            ff.setSize(portrait.transposed());
            QCOMPARE(ff.surface(), QStringLiteral("phone"));
            QCOMPARE(ff.orientation(), QStringLiteral("landscape"));
        }
        for (const QSize &desk : {QSize(1280, 720), QSize(1366, 768), QSize(1920, 1080)})
            QCOMPARE(FormFactor(desk, 1, FormFactor::Pointer).surface(), QStringLiteral("desktop"));
        QCOMPARE(FormFactor(QSize(820, 1180), 1, FormFactor::Touch).surface(), QStringLiteral("tablet"));
    }
    // The shorter side decides, and only a touch screen makes a phone or a tablet.
    void surfaceFromShorterSideAndTouch_data() {
        QTest::addColumn<QSize>("dp");
        QTest::addColumn<int>("inputs");
        QTest::addColumn<QString>("surface");
        const int mouse = FormFactor::Pointer, touch = FormFactor::Touch, both = touch | mouse;
        QTest::newRow("1920x1080 at scale 2, no touch") << QSize(960, 540) << mouse << "desktop";
        QTest::newRow("upright monitor 768x1366") << QSize(768, 1366) << mouse << "desktop";
        QTest::newRow("upright monitor 864x1536") << QSize(864, 1536) << mouse << "desktop";
        QTest::newRow("small output, no input at all") << QSize(390, 844) << int(FormFactor::NoInput) << "desktop";
        QTest::newRow("tablet upright") << QSize(820, 1180) << touch << "tablet";
        QTest::newRow("tablet turned") << QSize(1180, 820) << touch << "tablet";
        QTest::newRow("phone upright") << QSize(390, 844) << touch << "phone";
        QTest::newRow("phone turned") << QSize(844, 390) << touch << "phone";
        QTest::newRow("shorter side 599") << QSize(599, 900) << touch << "phone";
        QTest::newRow("shorter side 600") << QSize(900, 600) << touch << "tablet";
        QTest::newRow("shorter side 1023") << QSize(1400, 1023) << touch << "tablet";
        QTest::newRow("shorter side 1024") << QSize(1024, 1400) << touch << "desktop";
        QTest::newRow("big touch monitor") << QSize(1920, 1080) << both << "desktop";
        QTest::newRow("small touch laptop") << QSize(1366, 768) << both << "tablet";
    }
    void surfaceFromShorterSideAndTouch() {
        QFETCH(QSize, dp);
        QFETCH(int, inputs);
        QFETCH(QString, surface);
        QCOMPARE(FormFactor(dp, 1, FormFactor::InputFlags(inputs)).surface(), surface);
    }
    void overrideEqualsTheRealOutput() {
        const struct { const char *name; QSize size; FormFactor::InputFlags in; } cases[] = {
            {"phone-portrait", QSize(412, 915), FormFactor::Touch}, {"phone-landscape", QSize(915, 412), FormFactor::Touch},
            {"desktop", QSize(1920, 1080), FormFactor::Pointer}};
        for (const auto &c : cases) {
            FormFactor real(c.size, 1, c.in);
            const QStringList want{real.sizeClass(), real.surface(), real.orientation(), real.inputType()};
            FormFactor::setOverride(QLatin1String(c.name));
            FormFactor other(QSize(700, 700), 1, FormFactor::Touch | FormFactor::Pointer);
            const QStringList got{other.sizeClass(), other.surface(), other.orientation(), other.inputType()};
            FormFactor::setOverride(QString());
            QCOMPARE(got, want);
        }
    }
    // Qt's stand-ins for a missing mouse and keyboard are not devices.
    void qtsPlaceholdersAreNotInput() {
        using T = QInputDevice::DeviceType;
        const QInputDevice pointer(QStringLiteral("core pointer"), 1, T::Mouse), keys(QStringLiteral("core keyboard"), 2, T::Keyboard);
        const QInputDevice touch(QStringLiteral("touchscreen"), 3, T::TouchScreen), mouse(QStringLiteral("USB Mouse"), 4, T::Mouse);
        QCOMPARE(FormFactor::inputsFrom({&pointer, &keys, &touch}), FormFactor::InputFlags(FormFactor::Touch));
        QCOMPARE(FormFactor::inputsFrom({&pointer, &keys, &touch, &mouse}), FormFactor::Touch | FormFactor::Pointer);
    }
    void breakpoints() {
        FormFactor ff(QSize(599, 900), 1, FormFactor::NoInput);
        QCOMPARE(ff.sizeClass(), QStringLiteral("compact"));
        ff.setSize(QSize(600, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("regular"));
        ff.setSize(QSize(1023, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("regular"));
        ff.setSize(QSize(1024, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
    }
    void orientationFromSize() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(ff.orientation(), QStringLiteral("portrait"));
        ff.setSize(QSize(915, 412));
        QCOMPARE(ff.orientation(), QStringLiteral("landscape"));
        ff.setSize(QSize(1920, 1080));
        QCOMPARE(ff.orientation(), QStringLiteral("landscape"));
        ff.setSize(QSize(1080, 1920));
        QCOMPARE(ff.orientation(), QStringLiteral("portrait"));
    }
    void inputTypeLive() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QSignalSpy spy(&ff, &FormFactor::changed);
        QCOMPARE(ff.inputType(), QStringLiteral("touch"));
        QCOMPARE(spy.count(), 0);

        ff.setInputs(FormFactor::Touch | FormFactor::Pointer);   // attach a keyboard / mouse
        QCOMPARE(ff.inputType(), QStringLiteral("both"));
        QCOMPARE(spy.count(), 1);

        ff.setInputs(FormFactor::Pointer);                       // touch screen unplugged
        QCOMPARE(ff.inputType(), QStringLiteral("pointer"));
        QCOMPARE(spy.count(), 2);

        ff.setInputs(FormFactor::Touch);                         // back to touch only
        QCOMPARE(ff.inputType(), QStringLiteral("touch"));
        QCOMPARE(spy.count(), 3);
    }
    void perOutputIndependence() {
        FormFactor phone(QSize(412, 915), 1, FormFactor::Touch);
        FormFactor desktop(QSize(1920, 1080), 1, FormFactor::Pointer);
        QCOMPARE(phone.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(phone.surface(), QStringLiteral("phone"));
        QCOMPARE(desktop.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(desktop.surface(), QStringLiteral("desktop"));
        QCOMPARE(phone.inputType(), QStringLiteral("touch"));
        QCOMPARE(desktop.inputType(), QStringLiteral("pointer"));
        // resizing one output does not move the other
        phone.setSize(QSize(1920, 1080));
        QCOMPARE(phone.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(desktop.sizeClass(), QStringLiteral("expanded"));
    }
    void safeAreas() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(ff.safeAreas(), (QVariantList{0.0, 0.0, 0.0, 0.0}));
        QSignalSpy spy(&ff, &FormFactor::changed);
        ff.setSafeAreas(QMarginsF(8, 12, 5, 20));                // QMarginsF is left, top, right, bottom
        QCOMPARE(ff.safeAreas(), (QVariantList{12.0, 20.0, 8.0, 5.0}));   // ours: top, bottom, left, right
        QCOMPARE(spy.count(), 1);
        ff.setSafeAreas(QMarginsF(8, 12, 5, 20));                // no change, no notify
        QCOMPARE(spy.count(), 1);
    }
    void envOverride() {
        FormFactor::setOverride(QLatin1String("phone-portrait"));
        FormFactor desktop(QSize(1920, 1080), 1, FormFactor::Pointer);
        QCOMPARE(desktop.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(desktop.inputType(), QStringLiteral("touch"));
        QCOMPARE(desktop.orientation(), QStringLiteral("portrait"));
        QCOMPARE(desktop.surface(), QStringLiteral("phone"));

        FormFactor::setOverride(QLatin1String("phone-landscape"));
        FormFactor phoneLand(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(phoneLand.sizeClass(), QStringLiteral("regular"));   // the width of a phone on its side
        QCOMPARE(phoneLand.orientation(), QStringLiteral("landscape"));
        QCOMPARE(phoneLand.surface(), QStringLiteral("phone"));

        FormFactor::setOverride(QLatin1String("desktop"));
        FormFactor phone(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(phone.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(phone.inputType(), QStringLiteral("pointer"));
        QCOMPARE(phone.orientation(), QStringLiteral("landscape"));
        QCOMPARE(phone.surface(), QStringLiteral("desktop"));

        FormFactor::setOverride(QString());
        FormFactor back(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(back.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(back.surface(), QStringLiteral("phone"));
        QCOMPARE(back.inputType(), QStringLiteral("touch"));
        QCOMPARE(back.orientation(), QStringLiteral("portrait"));
    }
    void overrideNotifies() {
        FormFactor::setOverride(QString());
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QSignalSpy spy(&ff, &FormFactor::changed);
        FormFactor::setOverride(QLatin1String("desktop"));
        QCOMPARE(spy.count(), 1);
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
        FormFactor::setOverride(QLatin1String("desktop"));       // same, no notify
        QCOMPARE(spy.count(), 1);
        FormFactor::setOverride(QString());
        QCOMPARE(spy.count(), 2);
        FormFactor::setOverride(QString());
    }
    // main() runs this at scale 2, as on a phone: the screen's geometry is already in dp.
    void forWindowUsesLogicalSize() {
        QWindow w;
        QScreen *s = w.screen();
        QVERIFY(s);
        QCOMPARE(s->devicePixelRatio(), 2.0);   // control: at 1 a double division would not show
        QObject owner;
        FormFactor *ff = FormFactor::forWindow(&w, &owner);
        QCOMPARE(ff->parent(), &owner);
        QCOMPARE(ff->size(), s->geometry().size());
        QCOMPARE(ff->devicePixelRatio(), 2.0);
    }
    void forWindowFollowsGeometry() {
        QWindow w;
        QScreen *s = w.screen();
        QObject owner;
        FormFactor *ff = FormFactor::forWindow(&w, &owner);
        ff->setSize(QSize(1, 1));
        emit s->geometryChanged(s->geometry());
        QCOMPARE(ff->size(), s->geometry().size());
    }
    void forWindowWithoutAWindow() {
        QObject owner;
        QCOMPARE(FormFactor::forWindow(nullptr, &owner)->surface(), QStringLiteral("desktop"));
    }
    // A laptop's touchpad must not switch the shell to its touch layout.
    void touchpadIsAPointer() {
        using T = QInputDevice::DeviceType;
        QCOMPARE(FormFactor::inputFlagsFor(T::TouchPad), FormFactor::InputFlags(FormFactor::Pointer));
        QCOMPARE(FormFactor::inputFlagsFor(T::TouchScreen), FormFactor::InputFlags(FormFactor::Touch));
        QCOMPARE(FormFactor::inputFlagsFor(T::Mouse), FormFactor::InputFlags(FormFactor::Pointer));
        QCOMPARE(FormFactor::inputFlagsFor(T::Unknown), FormFactor::InputFlags(FormFactor::NoInput));
    }
};

int main(int argc, char **argv) {
    qputenv("QT_SCALE_FACTOR", "2");
    QGuiApplication app(argc, argv);
    TestFormFactor t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_formfactor.moc"
