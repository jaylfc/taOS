// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QScreen>
#include <QtTest>

#include "formfactor.h"

// FormFactor: one instance per output, every property NOTIFYs changed. Size
// class from logical width in dp (compact < 600, regular 600-1023, expanded
// >= 1024), live inputType, orientation, safeAreas, surface derived from the
// size class, overridable with TAOS_FORM_FACTOR.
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

        ff.setSize(QSize(1200, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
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
        QCOMPARE(phoneLand.sizeClass(), QStringLiteral("compact"));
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
    void forScreenUsesLogicalSize() {
        QScreen *s = QGuiApplication::primaryScreen();
        QVERIFY(s);
        QCOMPARE(s->devicePixelRatio(), 2.0);   // control: at 1 a double division would not show
        QObject owner;
        FormFactor *ff = FormFactor::forScreen(s, &owner);
        QCOMPARE(ff->parent(), &owner);
        QCOMPARE(ff->size(), s->geometry().size());
        QCOMPARE(ff->devicePixelRatio(), 2.0);
    }
    void forScreenFollowsGeometry() {
        QScreen *s = QGuiApplication::primaryScreen();
        QObject owner;
        FormFactor *ff = FormFactor::forScreen(s, &owner);
        ff->setSize(QSize(1, 1));
        emit s->geometryChanged(s->geometry());
        QCOMPARE(ff->size(), s->geometry().size());
    }
    void forScreenWithoutAScreen() {
        QObject owner;
        QCOMPARE(FormFactor::forScreen(nullptr, &owner)->surface(), QStringLiteral("desktop"));
    }
    // A laptop's touchpad must not switch the shell to its touch layout.
    void touchpadIsAPointer() {
        using T = QInputDevice::DeviceType;
        QCOMPARE(FormFactor::inputFlagsFor(T::TouchPad), FormFactor::InputFlags(FormFactor::Pointer));
        QCOMPARE(FormFactor::inputFlagsFor(T::TouchScreen), FormFactor::InputFlags(FormFactor::Touch));
        QCOMPARE(FormFactor::inputFlagsFor(T::Mouse), FormFactor::InputFlags(FormFactor::Pointer));
        QCOMPARE(FormFactor::inputFlagsFor(T::Unknown), FormFactor::InputFlags(FormFactor::NoInput));
    }
    void remoteOverrideSetAndRevert() {
        FormFactor::setOverride(QString());
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        ff.setSafeAreas(QMarginsF(1, 2, 3, 4));
        QSignalSpy spy(&ff, &FormFactor::changed);
        QVERIFY(!ff.hasRemoteOverride());
        QVERIFY(ff.setRemoteOverride(QStringLiteral("stream-engine"), QStringLiteral("expanded"),
                                     QStringLiteral("landscape"), QMarginsF(8, 12, 5, 20),
                                     QStringLiteral("both")));
        QVERIFY(ff.hasRemoteOverride());
        QCOMPARE(ff.remoteOverrideOwner(), QStringLiteral("stream-engine"));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
        QCOMPARE(ff.orientation(), QStringLiteral("landscape"));
        QCOMPARE(ff.inputType(), QStringLiteral("both"));
        QCOMPARE(ff.safeAreas(), (QVariantList{12.0, 20.0, 8.0, 5.0}));
        QCOMPARE(spy.count(), 1);

        ff.setSafeAreas(QMarginsF(6, 7, 9, 10));   // the output's own, hidden until revert
        QCOMPARE(ff.safeAreas(), (QVariantList{12.0, 20.0, 8.0, 5.0}));
        QCOMPARE(spy.count(), 1);

        QVERIFY(ff.revertRemoteOverride(QStringLiteral("stream-engine")));
        QVERIFY(!ff.hasRemoteOverride());
        QCOMPARE(ff.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(ff.surface(), QStringLiteral("phone"));
        QCOMPARE(ff.orientation(), QStringLiteral("portrait"));
        QCOMPARE(ff.inputType(), QStringLiteral("touch"));
        QCOMPARE(ff.safeAreas(), (QVariantList{7.0, 10.0, 6.0, 9.0}));
        QCOMPARE(spy.count(), 2);
    }
    void remoteOverrideRefusesOtherCallers() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QVERIFY(!ff.setRemoteOverride(QString(), QStringLiteral("expanded"), QStringLiteral("landscape"),
                                      QMarginsF(), QStringLiteral("touch")));
        QVERIFY(!ff.hasRemoteOverride());
        QVERIFY(ff.setRemoteOverride(QStringLiteral("engine-a"), QStringLiteral("expanded"),
                                     QStringLiteral("landscape"), QMarginsF(), QStringLiteral("touch")));
        QVERIFY(!ff.setRemoteOverride(QStringLiteral("engine-b"), QStringLiteral("regular"),
                                      QStringLiteral("landscape"), QMarginsF(), QStringLiteral("touch")));
        QVERIFY(!ff.revertRemoteOverride(QStringLiteral("engine-b")));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
        QVERIFY(ff.revertRemoteOverride(QStringLiteral("engine-a")));
        QVERIFY(!ff.hasRemoteOverride());
    }
    void remoteOverrideScopedPerOutput() {
        FormFactor phone(QSize(412, 915), 1, FormFactor::Touch);
        FormFactor desktop(QSize(1920, 1080), 1, FormFactor::Pointer);
        QVERIFY(phone.setRemoteOverride(QStringLiteral("engine-a"), QStringLiteral("regular"),
                                        QStringLiteral("portrait"), QMarginsF(8, 12, 5, 20),
                                        QStringLiteral("touch")));
        QCOMPARE(phone.surface(), QStringLiteral("tablet"));
        QCOMPARE(desktop.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(desktop.surface(), QStringLiteral("desktop"));
        QCOMPARE(desktop.orientation(), QStringLiteral("landscape"));
        QCOMPARE(desktop.inputType(), QStringLiteral("pointer"));
        QCOMPARE(desktop.safeAreas(), (QVariantList{0.0, 0.0, 0.0, 0.0}));
    }
    void namedOverrideBeatsRemoteOverride() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QVERIFY(ff.setRemoteOverride(QStringLiteral("engine-a"), QStringLiteral("regular"),
                                     QStringLiteral("landscape"), QMarginsF(8, 12, 5, 20),
                                     QStringLiteral("both")));
        FormFactor::setOverride(QStringLiteral("desktop"));
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
        QCOMPARE(ff.inputType(), QStringLiteral("pointer"));
        QCOMPARE(ff.safeAreas(), (QVariantList{0.0, 0.0, 0.0, 0.0}));
        FormFactor::setOverride(QString());
        QCOMPARE(ff.surface(), QStringLiteral("tablet"));
        QCOMPARE(ff.safeAreas(), (QVariantList{12.0, 20.0, 8.0, 5.0}));
    }
};

int main(int argc, char **argv) {
    qputenv("QT_SCALE_FACTOR", "2");
    QGuiApplication app(argc, argv);
    TestFormFactor t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_formfactor.moc"
