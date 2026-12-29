// SPDX-License-Identifier: AGPL-3.0-or-later
// The shared parts of the new look (Avatar, PersonRow, GroupHeader, PillButton, RoundButton, SearchField, AskCard,
// SideList), on the real components in a real window: names and roles, keyboard, what a phone gets, what a long
// question may and may not do, and that no new part carries a colour of its own.
#include <QAccessible>
#include <QRegularExpression>
#include <QTemporaryDir>

#include "kitprobe.h"
#include "taosqt/qmlregister.h"

using namespace Qt::StringLiterals;

namespace {

// a phone is a narrow window in a process started as the phone starts apps; read per engine
struct Phone
{
    explicit Phone(bool on) { qputenv("TAOS_PHONE_CHROME", on ? "1" : "0"); }
    ~Phone() { qunsetenv("TAOS_PHONE_CHROME"); }
};

QQuickItem *named(QQuickWindow *w, const QString &name) { return itemNamed(w->contentItem(), name); }

QQuickItem *firstChild(QQuickItem *root, const std::function<bool(QQuickItem *)> &pred)
{
    if (!root || pred(root))
        return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *r = firstChild(c, pred))
            return r;
    return nullptr;
}

const QString Short = u"Can I restart your phone tonight?"_s;
const QString Long = u"Can I delete the old backups on the home server, all seven folders of them, including the ones "
                     "from before the move, the photos from the summer, the two copies of the shopping list, the "
                     "recordings, the notes about the garden and everything else that has not been opened this year?"_s;

QString ask(const QString &question, const QString &detail, int width)
{
    return u"AskCard { objectName: \"ask\"; width: %1; question: \"%2\"; detail: \"%3\" }"_s.arg(width).arg(question, detail);
}

} // namespace

class TstLookParts : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void initTestCase() { Taos::registerQmlTypes(); }

    void everyIconTheLookNamesExists()
    {
        KitProbe k;
        auto g = k.make(u"Glyph {}"_s);
        QVERIFY(g);
        const QVariant v = g->property("paths");
        const QVariantMap known = v.metaType() == QMetaType::fromType<QJSValue>() ? v.value<QJSValue>().toVariant().toMap() : v.toMap();
        QStringList missing;
        for (const char *name : {"search", "x", "check", "chevron-down", "plus", "user", "bot", "users", "message", "more",
                                 "folder", "code", "tag", "terminal"})
            if (!known.contains(QLatin1String(name)))
                missing << QLatin1String(name);
        QVERIFY2(missing.isEmpty(), qPrintable(u"no glyph named: "_s + missing.join(u", "_s)));
    }

    void roundButtonIconIsCentred()
    {
        KitProbe k;
        auto w = k.window(36, 36, u"RoundButton { glyph: \"x\"; accessibleName: \"Reject\" }"_s);
        QVERIFY(w);
        const QImage img = w->grabWindow();
        // the ink of the cross is what is darker than the button's own fill
        const QColor fill = img.pixelColor(18, 4);
        QRect ink;
        for (int y = 6; y < 30; ++y)
            for (int x = 6; x < 30; ++x)
                if (qAbs(img.pixelColor(x, y).lightness() - fill.lightness()) > 60)
                    ink |= QRect(x, y, 1, 1);
        QVERIFY(!ink.isEmpty());
        const QPointF c = QRectF(ink).center();
        QVERIFY2(qAbs(c.x() - 18) <= 1 && qAbs(c.y() - 18) <= 1,
                 qPrintable(u"ink centred at %1,%2 of 18,18"_s.arg(c.x()).arg(c.y())));
    }

    void roundButtonWithoutANameWarns()
    {
        KitProbe k;
        QTest::ignoreMessage(QtWarningMsg, QRegularExpression(u"RoundButton: no accessibleName"_s));
        QTest::failOnWarning(QRegularExpression(u"RoundButton"_s));
        auto w = k.window(100, 100, u"RoundButton { glyph: \"x\" }"_s);
        QVERIFY(w);
    }

    void phonePartsAreAtLeastFortyFour_data()
    {
        QTest::addColumn<QString>("qml");
        QTest::addColumn<qreal>("desktop");
        QTest::addColumn<qreal>("phone");
        QTest::newRow("round") << u"RoundButton { objectName: \"t\"; glyph: \"x\"; accessibleName: \"Close\" }"_s << 36.0 << 44.0;
        QTest::newRow("big pill") << u"PillButton { objectName: \"t\"; big: true; text: \"Reply\" }"_s << 36.0 << 44.0;
        QTest::newRow("search") << u"SearchField { objectName: \"t\"; width: 200 }"_s << 38.0 << 44.0;
        QTest::newRow("group") << u"GroupHeader { objectName: \"t\"; title: \"Builders\"; count: 3 }"_s << 28.0 << 44.0;
        QTest::newRow("person") << u"PersonRow { objectName: \"t\"; name: \"Slate\"; status: \"Idle\" }"_s << 54.0 << 64.0;
    }
    void phonePartsAreAtLeastFortyFour()
    {
        QFETCH(QString, qml);
        QFETCH(qreal, desktop);
        QFETCH(qreal, phone);
        for (const bool on : {true, false}) {
            Phone p(on);
            KitProbe k;
            auto w = k.window(on ? 390 : 1200, 600, u"Item { x: 20; y: 100\n%1 }"_s.arg(qml));
            QVERIFY(w);
            auto *t = named(w.get(), u"t"_s);
            QVERIFY(t);
            QCOMPARE(t->height(), on ? phone : desktop);
            if (on) // the hit area, not only the drawn box
                QVERIFY(t->contains({t->width() / 2, t->height() / 2 - 21}) && t->contains({t->width() / 2, t->height() / 2 + 21}));
        }
    }

    void aLongQuestionHasNoTickButOpen_data()
    {
        QTest::addColumn<QString>("question");
        QTest::addColumn<QString>("detail");
        QTest::addColumn<int>("width");
        QTest::addColumn<bool>("tick");
        QTest::newRow("short") << Short << u"It takes about two minutes."_s << 832 << true;
        QTest::newRow("short, narrow") << Short << u"It takes about two minutes."_s << 350 << true;
        QTest::newRow("exactly four lines") << u"One?"_s << u"two\\nthree\\nfour"_s << 832 << true;
        QTest::newRow("five lines") << u"One?"_s << u"two\\nthree\\nfour\\nfive"_s << 832 << false;
        QTest::newRow("long question") << Long << QString() << 560 << false;
        QTest::newRow("long detail") << Short << Long << 560 << false;
        QTest::newRow("one long word") << Short << QString(600, u'w') << 560 << false;
        QTest::newRow("no width yet") << Short << QString() << 0 << false;
    }
    void aLongQuestionHasNoTickButOpen()
    {
        QFETCH(QString, question);
        QFETCH(QString, detail);
        QFETCH(int, width);
        QFETCH(bool, tick);
        KitProbe k;
        auto w = k.window(900, 600, ask(question, detail, width));
        QVERIFY(w);
        auto *yes = named(w.get(), u"askApprove"_s);
        auto *open = named(w.get(), u"askOpen"_s);
        auto *q = named(w.get(), u"askQuestion"_s);
        auto *d = named(w.get(), u"askDetail"_s);
        QVERIFY(yes && open && q && d);
        QCOMPARE(yes->isVisible(), tick);
        QCOMPARE(open->isVisible(), !tick);
        if (tick) { // whatever may be approved is shown whole
            QVERIFY(!q->property("truncated").toBool());
            QVERIFY(!d->property("truncated").toBool());
        } else if (width > 0) {
            const int lines = q->property("lineCount").toInt() + (d->isVisible() ? d->property("lineCount").toInt() : 0);
            QVERIFY2(lines <= 4, qPrintable(QString::number(lines)));
        }
        if (width > 0) { // no button leaves the card
            auto *card = named(w.get(), u"ask"_s);
            for (const char *b : {"askReply", "askReject", "askApprove", "askOpen"}) {
                auto *item = named(w.get(), QLatin1String(b));
                if (item->isVisible())
                    QVERIFY2(card->mapRectFromItem(item, item->boundingRect()).right() <= card->width(), b);
            }
        }
    }

    void theCrossAndTheTickHaveNamesAndKeys()
    {
        KitProbe k;
        auto w = k.window(900, 600, ask(Short, QString(), 832));
        QVERIFY(w);
        auto *card = named(w.get(), u"ask"_s);
        QSignalSpy approved(card, SIGNAL(approve()));
        for (const auto &[object, name] : {std::pair{u"askReject"_s, u"Reject"_s}, std::pair{u"askApprove"_s, u"Approve"_s}}) {
            auto *b = named(w.get(), object);
            auto *iface = QAccessible::queryAccessibleInterface(b);
            QVERIFY(iface);
            QCOMPARE(iface->text(QAccessible::Name), name);
        }
        auto *yes = named(w.get(), u"askApprove"_s);
        yes->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(yes->property("visualFocus").toBool());
        QTest::keyClick(w.get(), Qt::Key_Return);
        QCOMPARE(approved.count(), 1);
    }

    void aLongNameEndsInDotsAndKeepsTheTime()
    {
        KitProbe k;
        auto w = k.window(312, 100, u"PersonRow { width: 312; name: \"The agent with the longest name anybody ever gave one\"\n"
                                    "status: \"Writing a status that also goes on and on and on for ever\"; time: \"2 min\"\n"
                                    "labels: [{text: \"devices\", tone: \"teal\"}]; newCount: 140 }"_s);
        QVERIFY(w);
        auto *who = named(w.get(), u"personName"_s);
        auto *status = named(w.get(), u"personStatus"_s);
        auto *label = named(w.get(), u"personLabel"_s);
        auto *mark = named(w.get(), u"personMark"_s);
        QVERIFY(who && status && label && mark);
        QVERIFY(who->property("truncated").toBool());
        QVERIFY(status->property("truncated").toBool());
        QVERIFY(!label->isVisible()); // left out whole, never cut
        QVERIFY(mark->mapToScene(QPointF(mark->width(), 0)).x() <= 302);
        QVERIFY(status->mapToScene(QPointF(status->width(), 0)).x() <= mark->mapToScene(QPointF(0, 0)).x());
    }

    void rowsAndGroupsWorkFromTheKeyboard()
    {
        KitProbe k;
        auto w = k.window(312, 200, u"Column { PersonRow { objectName: \"p\"; name: \"Slate\"; status: \"Idle\"; time: \"1 h\"; newCount: 2 }\n"
                                    "GroupHeader { objectName: \"g\"; title: \"Builders\"; count: 3 } }"_s);
        QVERIFY(w);
        auto *p = named(w.get(), u"p"_s);
        auto *g = named(w.get(), u"g"_s);
        QSignalSpy chosen(p, SIGNAL(clicked()));
        p->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w.get(), Qt::Key_Return);
        QCOMPARE(chosen.count(), 1);
        QTest::keyClick(w.get(), Qt::Key_Space);
        QCOMPARE(chosen.count(), 2);
        auto *row = QAccessible::queryAccessibleInterface(p);
        QVERIFY(row);
        QCOMPARE(row->text(QAccessible::Name), u"Slate"_s);
        QCOMPARE(row->text(QAccessible::Description), u"Idle, 1 h, 2 new"_s);

        g->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(g->property("visualFocus").toBool());
        QTest::keyClick(w.get(), Qt::Key_Space);
        QCOMPARE(g->property("open").toBool(), false);
        QTest::keyClick(w.get(), Qt::Key_Return);
        QCOMPARE(g->property("open").toBool(), true);
        auto *head = QAccessible::queryAccessibleInterface(g);
        QVERIFY(head);
        QCOMPARE(head->role(), QAccessible::Heading);
    }

    void avatarColourIsSteadyAndTheAgentsOwnWins()
    {
        KitProbe k;
        auto a = k.make(u"Avatar { filled: true; key: \"agt_1\"; name: \"Slate\" }"_s);
        auto b = k.make(u"Avatar { filled: true; key: \"agt_1\"; name: \"Renamed\" }"_s);
        auto own = k.make(u"Avatar { filled: true; key: \"agt_1\"; agentColor: Look.fillHue(\"pink\") }"_s);
        auto pink = k.make(u"QtObject { property color c: Look.fillHue(\"pink\") }"_s);
        auto quiet = k.make(u"Avatar { name: \"Slate\" }"_s);
        QVERIFY(a && b && own && pink && quiet);
        QCOMPARE(a->property("color"), b->property("color"));
        QCOMPARE(a->property("color").value<QColor>().alpha(), 255);
        QCOMPARE(own->property("color").value<QColor>(), pink->property("c").value<QColor>());
        QVERIFY(quiet->property("color").value<QColor>().alpha() < 255); // today's look is unchanged
    }

    void aPictureIsRound()
    {
        QTemporaryDir dir;
        QImage red(80, 60, QImage::Format_RGB32);
        red.fill(Qt::red);
        QVERIFY(red.save(dir.filePath(u"p.png"_s)));
        KitProbe k;
        auto w = k.window(64, 64, u"Avatar { filled: true; size: 64; picture: \"%1\" }"_s.arg(QUrl::fromLocalFile(dir.filePath(u"p.png"_s)).toString()));
        QVERIFY(w);
        QTRY_COMPARE(w->grabWindow().pixelColor(32, 32), QColor(Qt::red));
        QTRY_COMPARE(w->grabWindow().pixelColor(2, 2), QColor(Qt::white)); // outside the circle
    }

    void sideListIsThreeHundredAndThirtySixOrTheWholeWindow()
    {
        for (const int width : {1240, 390}) {
            KitProbe k;
            auto w = k.window(width, 600, u"SideList { objectName: \"s\"; height: 600; title: \"Agents\"; actionGlyph: \"plus\"; "
                                          "actionName: \"New agent\"; filterGlyph: \"tag\"; filterName: \"Filter by label\" }"_s);
            QVERIFY(w);
            auto *s = named(w.get(), u"s"_s);
            QVERIFY(s && named(w.get(), u"sideAction"_s) && named(w.get(), u"sideSearch"_s) && named(w.get(), u"sideFilter"_s));
            QCOMPARE(s->width(), width == 390 ? 390.0 : 336.0);
        }
    }

    void aDangerPillSaysItInTheDangerColour()
    {
        KitProbe k;
        auto token = k.make(u"QtObject { property color danger: Look.danger; property color text: Look.text }"_s);
        const QColor danger = token->property("danger").value<QColor>();
        const QColor plainInk = token->property("text").value<QColor>();
        auto w = k.window(400, 200, u"Column { PillButton { objectName: \"d\"; big: true; glyph: \"stop\"; text: \"Stop\"; danger: true } "
                                    "PillButton { objectName: \"p\"; big: true; glyph: \"stop\"; text: \"Stop\" } "
                                    "PillButton { objectName: \"s\"; big: true; text: \"Go\"; variant: \"primary\"; danger: true } "
                                    "PillButton { objectName: \"o\"; big: true; text: \"Off\"; enabled: false; danger: true } }"_s);
        QVERIFY(w);
        auto words = [&](const QString &pill, const QString &text) {
            return firstChild(named(w.get(), pill), [&](QQuickItem *i) { return i->property("text").toString() == text && i->property("color").isValid(); });
        };
        auto glyph = [&](const QString &pill) {
            return firstChild(named(w.get(), pill), [](QQuickItem *i) { return i->property("name").toString() == u"stop"_s; });
        };
        QVERIFY(words(u"d"_s, u"Stop"_s) && glyph(u"d"_s) && words(u"p"_s, u"Stop"_s) && glyph(u"p"_s) && words(u"s"_s, u"Go"_s)
                && words(u"o"_s, u"Off"_s));
        QCOMPARE(words(u"d"_s, u"Stop"_s)->property("color").value<QColor>(), danger);
        QCOMPARE(glyph(u"d"_s)->property("color").value<QColor>(), danger);
        QCOMPARE(words(u"p"_s, u"Stop"_s)->property("color").value<QColor>(), plainInk); // the default is as it was
        QCOMPARE(glyph(u"p"_s)->property("color").value<QColor>(), plainInk);
        QVERIFY(words(u"s"_s, u"Go"_s)->property("color").value<QColor>() != danger);
        QVERIFY(words(u"o"_s, u"Off"_s)->property("color").value<QColor>() != danger);
    }

    void aSideListShowsAnActiveFilter()
    {
        KitProbe k;
        auto w = k.window(1240, 600, u"SideList { objectName: \"s\"; height: 600; title: \"Agents\"; filterGlyph: \"filter\"; "
                                     "filterName: \"Filter\"; searchObjectName: \"searchField\" }"_s);
        QVERIFY(w);
        auto *s = named(w.get(), u"s"_s);
        auto *b = named(w.get(), u"sideFilter"_s);
        QVERIFY(s && b);
        QCOMPARE(s->property("filterItem").value<QQuickItem *>(), b);
        QVERIFY(!b->property("primary").toBool());
        s->setProperty("filterActive", true);
        QVERIFY(b->property("primary").toBool());
        // the search box can be named by the app, and is handed out for focus
        auto *box = named(w.get(), u"searchField"_s);
        QVERIFY(box);
        QCOMPARE(s->property("searchItem").value<QQuickItem *>(), box);
    }

    void aProblemRowIsInTheDangerColourUnlessOffline()
    {
        KitProbe k;
        auto token = k.make(u"QtObject { property color danger: Look.danger; property color third: Look.textTertiary; property color second: Look.textSecondary }"_s);
        auto w = k.window(400, 100, u"PersonRow { objectName: \"r\"; width: 320; name: \"Analyst\"; status: \"Error\" }"_s);
        QVERIFY(w);
        auto *r = named(w.get(), u"r"_s);
        auto *status = named(w.get(), u"personStatus"_s);
        QVERIFY(r && status);
        auto ink = [&] { return status->property("color").value<QColor>(); };
        auto bold = [&] { return status->property("font").value<QFont>().weight() >= QFont::DemiBold; };
        QCOMPARE(ink(), token->property("second").value<QColor>()); // the default is as it was
        QVERIFY(!bold());
        r->setProperty("problem", true);
        QCOMPARE(ink(), token->property("danger").value<QColor>());
        QVERIFY(bold());
        r->setProperty("offline", true);
        QCOMPARE(ink(), token->property("third").value<QColor>());
    }

    // the parts the Settings app added: each is off unless asked for
    void aHeldSegmentedWaitsForItsOwner()
    {
        KitProbe k;
        auto w = k.window(400, 100, u"Column { Segmented { objectName: \"h\"; pill: true; held: true; currentId: \"a\"; "
                                    "model: [{id: \"a\", text: \"A\"}, {id: \"b\", text: \"B\"}] } "
                                    "Segmented { objectName: \"p\"; currentId: \"a\"; model: [{id: \"a\", text: \"A\"}, {id: \"b\", text: \"B\"}] } }"_s);
        QVERIFY(w);
        auto *h = named(w.get(), u"h"_s);
        auto *p = named(w.get(), u"p"_s);
        QVERIFY(h && p);
        QCOMPARE(p->implicitHeight(), 32.0); // the default is as it was
        QCOMPARE(h->implicitHeight(), 36.0);
        QSignalSpy asked(h, SIGNAL(activated(QString)));
        h->forceActiveFocus();
        QTest::keyClick(w.get(), Qt::Key_Right);
        QCOMPARE(asked.size(), 1);
        QCOMPARE(asked.first().first().toString(), u"b"_s);
        QCOMPARE(h->property("currentId").toString(), u"a"_s);
        p->forceActiveFocus();
        QTest::keyClick(w.get(), Qt::Key_Right);
        QCOMPARE(p->property("currentId").toString(), u"b"_s);
    }

    void aSwitchHasANameAndFlipsFromTheKeyboard()
    {
        KitProbe k;
        auto w = k.window(400, 100, u"TaosSwitch { objectName: \"t\"; label: \"Reduce motion\" }"_s);
        QVERIFY(w);
        auto *t = named(w.get(), u"t"_s);
        QVERIFY(t);
        auto *a = QAccessible::queryAccessibleInterface(t);
        QVERIFY(a);
        QCOMPARE(a->text(QAccessible::Name), u"Reduce motion"_s);
        QSignalSpy flipped(t, SIGNAL(flipped(bool)));
        t->forceActiveFocus();
        QTest::keyClick(w.get(), Qt::Key_Space);
        QCOMPARE(flipped.size(), 1);
        QVERIFY(flipped.first().first().toBool());
    }

    // A tap asks; the knob moves when what is stored does, so a refused change never shows.
    void aSwitchShowsWhatIsStored()
    {
        KitProbe k;
        auto w = k.window(400, 100, u"Item { property bool stored: false; "
                                    "TaosSwitch { objectName: \"t\"; label: \"Bluetooth\"; checked: parent.stored } }"_s);
        QVERIFY(w);
        auto *t = named(w.get(), u"t"_s);
        QSignalSpy flipped(t, SIGNAL(flipped(bool)));
        t->forceActiveFocus();
        QTest::keyClick(w.get(), Qt::Key_Space);
        QCOMPARE(flipped.size(), 1);
        QVERIFY(flipped.first().first().toBool());
        QCOMPARE(t->property("checked").toBool(), false);           // refused: nothing was stored
        t->parentItem()->setProperty("stored", true);
        QCOMPARE(t->property("checked").toBool(), true);            // and the binding still holds
        QTest::keyClick(w.get(), Qt::Key_Space);
        QCOMPARE(flipped.size(), 2);
        QVERIFY(!flipped.last().first().toBool());
        t->parentItem()->setProperty("stored", false);
        QCOMPARE(t->property("checked").toBool(), false);
    }

    void aSearchFieldSaysEscapeWasPressed()
    {
        KitProbe k;
        auto w = k.window(400, 100, u"SearchField { objectName: \"f\"; text: \"zoom\" }"_s);
        QVERIFY(w);
        auto *f = named(w.get(), u"f"_s);
        QVERIFY(f);
        QSignalSpy escaped(f, SIGNAL(escaped()));
        QVERIFY(escaped.isValid());
        f->forceActiveFocus();
        QTest::keyClick(w.get(), Qt::Key_Escape);
        QCOMPARE(f->property("text").toString(), QString());
        QCOMPARE(escaped.size(), 1);
    }

    void aPillFieldAndDropDownAreRoundAndOtherwiseAsTheyWere()
    {
        KitProbe k;
        auto w = k.window(500, 200, u"Column { TaosField { objectName: \"f\"; width: 200 } TaosField { objectName: \"pf\"; width: 200; pill: true } "
                                    "TaosCombo { objectName: \"c\"; width: 200; model: [\"a\"] } TaosCombo { objectName: \"pc\"; width: 200; model: [\"a\"]; pill: true } }"_s);
        QVERIFY(w);
        auto radius = [&](const QString &name) {
            auto *bg = named(w.get(), name)->property("background").value<QQuickItem *>();
            return bg->property("radius").toDouble();
        };
        auto height = [&](const QString &name) { return named(w.get(), name)->height(); };
        QCOMPARE(radius(u"pf"_s), height(u"pf"_s) / 2);
        QCOMPARE(radius(u"pc"_s), height(u"pc"_s) / 2);
        QCOMPARE(radius(u"f"_s), 8.0);
        QCOMPARE(radius(u"c"_s), 8.0);
    }

    void aFillingSegmentedSharesItsWidth()
    {
        KitProbe k;
        auto w = k.window(500, 200, u"Column { Segmented { objectName: \"s\"; width: 300; fill: true; pill: true; "
                                    "model: [{id: \"a\", text: \"A\"}, {id: \"b\", text: \"A much longer choice\"}] } "
                                    "Segmented { objectName: \"p\"; model: [{id: \"a\", text: \"A\"}, {id: \"b\", text: \"A much longer choice\"}] } }"_s);
        QVERIFY(w);
        auto widths = [&](const QString &name) {
            QList<double> out;
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (i->inherits("QQuickAbstractButton"))
                    out << i->width();
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(named(w.get(), name));
            return out;
        };
        QTRY_COMPARE(widths(u"s"_s).size(), 2);
        QTRY_VERIFY(qAbs(widths(u"s"_s).at(0) - widths(u"s"_s).at(1)) <= 1);
        QVERIFY(widths(u"p"_s).at(0) < widths(u"p"_s).at(1)); // the default is as it was
    }

    void theNewGlyphsExist()
    {
        KitProbe k;
        auto g = k.make(u"Glyph {}"_s);
        QVERIFY(g);
        const QVariant v = g->property("paths");
        const QVariantMap known = v.metaType() == QMetaType::fromType<QJSValue>() ? v.value<QJSValue>().toVariant().toMap() : v.toMap();
        for (const char *name : {"wifi", "monitor", "volume", "bluetooth", "dock", "window", "cable", "headphones", "mouse"})
            QVERIFY2(known.contains(QLatin1String(name)), name);
    }

    // the optional parts of the new Store look: off unless asked for, so the apps that use these parts look as before
    void theNewOptionsAreOffUnlessAskedFor()
    {
        KitProbe k;
        for (const char *qml : {"AppTile {}", "SidebarItem {}", "SectionHeader {}", "StatusBanner {}", "CoverArt {}"}) {
            auto o = k.make(QString::fromLatin1(qml));
            QVERIFY2(o, qml);
            for (const char *prop : {"plate", "roomy", "strong", "wrap", "fromTop"})
                if (o->property(prop).isValid())
                    QVERIFY2(!o->property(prop).toBool(), qml);
        }
        auto plain = k.make(u"SidebarItem { text: \"a\" }"_s);
        auto roomy = k.make(u"SidebarItem { text: \"a\"; roomy: true }"_s);
        QVERIFY(plain && roomy);
        QCOMPARE(plain->property("implicitHeight").toInt(), 34);
        QCOMPARE(roomy->property("implicitHeight").toInt(), 36);
    }

    void aRoomySidebarRowStillReachesFortyFourOnAPhone()
    {
        const Phone phone(true);
        KitProbe k;
        auto w = k.window(360, 200, u"SidebarItem { objectName: \"row\"; width: 300; text: \"Apps\"; roomy: true }"_s);
        QVERIFY(w);
        QQuickItem *row = named(w.get(), u"row"_s);
        QVERIFY(row);
        QCOMPARE(row->height(), 44.0);
    }

    void aWrappingBannerGrowsAndItsActionCanBeNamed()
    {
        KitProbe k;
        const QString words = u"A long sentence that does not fit on one line of a narrow window, so it has to go on."_s;
        auto w = k.window(360, 200, u"Column { width: 360; StatusBanner { objectName: \"b\"; width: 360; shown: true; wrap: true; text: \"%1\";"
                                    " actionText: \"Retry\"; actionObjectName: \"act\"; actionAccessibleName: \"Try the controller again\" } }"_s.arg(words));
        QVERIFY(w);
        QQuickItem *banner = named(w.get(), u"b"_s);
        QVERIFY(banner);
        QTRY_VERIFY(banner->height() > 36);
        QQuickItem *act = named(w.get(), u"act"_s);
        QVERIFY(act);
        QCOMPARE(act->property("accessibleName").toString(), u"Try the controller again"_s);
    }

    void noNewPartHasAColourOfItsOwn()
    {
        static const QRegularExpression literal(u"[\"']\\s*#[0-9a-fA-F]{3,8}\\s*[\"']|[\"']\\s*rgba?\\(|Qt\\.(rgba|hsla|hsva)\\(\\s*[0-9.]|"
                                                "[cC]olor\\s*:\\s*[\"'](?!transparent)[A-Za-z]+[\"']"_s);
        for (const char *part : {"Avatar", "ColorLabel", "PersonRow", "GroupHeader", "PillButton", "RoundButton", "SearchField",
                                 "AskCard", "SideList", "TaosSwitch"}) {
            QFile f(u"%1/Taos/Apps/%2.qml"_s.arg(QStringLiteral(KIT_DIR), QLatin1String(part)));
            QVERIFY2(f.open(QIODevice::ReadOnly), qPrintable(f.fileName()));
            const QString src = QString::fromUtf8(f.readAll());
            const auto m = literal.match(src);
            QVERIFY2(!m.hasMatch(), qPrintable(u"%1: %2"_s.arg(QLatin1String(part), m.captured())));
        }
    }
};

QTEST_MAIN(TstLookParts)
#include "tst_look_parts.moc"
