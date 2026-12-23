// SPDX-License-Identifier: AGPL-3.0-or-later
// The apps' own text items keep the spacing of a hyphen: figures of one width (tnum) are for numbers that are
// asked for them, not for every word ("Wi - Fi", "sign - in").
#include <QDir>

#include "kitprobe.h"

using namespace Qt::StringLiterals;

class TstTextFigures : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void anAppsTextSpacesHyphensAsPlainTextDoes_data()
    {
        QTest::addColumn<QString>("file");
        for (const char *f : {"settings/qml/Txt.qml", "setup/qml/Txt.qml", "activity/qml/Txt.qml"})
            QTest::newRow(f) << QString::fromLatin1(f);
    }
    void anAppsTextSpacesHyphensAsPlainTextDoes()
    {
        QFETCH(QString, file);
        const QString words = u"Wi-Fi sign-in P27-4K-USB-C e-mail re-run"_s;
        KitProbe k;
        QDir dir(QStringLiteral(APPS_SRC_DIR));
        QFile source(dir.filePath(file));
        QVERIFY(source.open(QIODevice::ReadOnly));
        QQmlComponent c(&k.engine);
        // Activity's text names its folder's palette; the others stand alone (and their folder's qmldir is for qrc)
        if (file.startsWith(u"activity/"_s))
            c.loadUrl(QUrl::fromLocalFile(dir.filePath(file)));
        else
            c.setData(source.readAll(), QUrl(u"qrc:/probe-txt.qml"_s));
        std::unique_ptr<QObject> txt(c.create());
        QVERIFY2(txt, qPrintable(c.errorString()));
        txt->setProperty("text", words);
        txt->setProperty("wrapMode", 0);
        auto plain = k.make(u"Text { text: \"%1\"; font.family: \"Inter\"; renderType: Text.NativeRendering }"_s.arg(words));
        QVERIFY(plain);
        plain->setProperty("font", txt->property("font").value<QFont>());
        QFont bare = txt->property("font").value<QFont>();
        bare.clearFeatures();
        plain->setProperty("font", bare);
        QCOMPARE(txt->property("implicitWidth").toReal(), plain->property("implicitWidth").toReal());
    }
};

QTEST_MAIN(TstTextFigures)
#include "tst_text_figures.moc"
