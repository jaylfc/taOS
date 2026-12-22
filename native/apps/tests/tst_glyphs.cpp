// SPDX-License-Identifier: AGPL-3.0-or-later
// The shared Glyph set: every name an app asks for exists, every shared name draws at the sizes used.
#include <QDirIterator>
#include <QJSValue>
#include <QRegularExpression>

#include "kitprobe.h"

using namespace Qt::StringLiterals;

namespace {

// // comments out, string aware.
QString stripComments(const QString &src)
{
    QString out;
    QChar quote;
    for (qsizetype i = 0; i < src.size(); ++i) {
        const QChar c = src.at(i);
        if (!quote.isNull()) {
            out += c;
            if (c == u'\\' && i + 1 < src.size())
                out += src.at(++i);
            else if (c == quote || c == u'\n')
                quote = QChar();
        } else if (c == u'"' || c == u'\'') {
            quote = c;
            out += c;
        } else if (c == u'/' && i + 1 < src.size() && src.at(i + 1) == u'/') {
            while (i < src.size() && src.at(i) != u'\n')
                ++i;
            out += u'\n';
        } else {
            out += c;
        }
    }
    return out;
}

// The `{ ... }` that starts at or after `from`.
QString block(const QString &s, qsizetype from)
{
    const qsizetype open = s.indexOf(u'{', from);
    int depth = 0;
    for (qsizetype i = open; open >= 0 && i < s.size(); ++i) {
        if (s.at(i) == u'{')
            ++depth;
        else if (s.at(i) == u'}' && --depth == 0)
            return s.mid(open, i - open + 1);
    }
    return {};
}

// The binding expression at `from`: up to `;`, `,`, `}` or a line end that does not continue.
QString expression(const QString &s, qsizetype from)
{
    int depth = 0;
    QChar quote;
    qsizetype i = from;
    for (; i < s.size(); ++i) {
        const QChar c = s.at(i);
        if (!quote.isNull()) {
            if (c == quote)
                quote = QChar();
            continue;
        }
        if (c == u'"') {
            quote = c;
        } else if (c == u'(' || c == u'[' || c == u'{') {
            ++depth;
        } else if (c == u')' || c == u']' || c == u'}') {
            if (depth == 0)
                break;
            --depth;
        } else if (depth == 0 && (c == u';' || c == u',')) {
            break;
        } else if (depth == 0 && c == u'\n') {
            const QString done = s.mid(from, i - from).trimmed();
            const QString next = s.mid(i + 1, 200).trimmed();
            if (done.endsWith(u'?') || done.endsWith(u':') || done.endsWith(u"||"_s) || next.startsWith(u'?')
                || next.startsWith(u':') || next.startsWith(u"||"_s))
                continue;
            break;
        }
    }
    return s.mid(from, i - from);
}

using Uses = QMap<QString, QString>;   // name -> first place

void note(Uses &uses, const QString &name, const QString &place)
{
    static const QRegularExpression valid(u"^[a-z0-9-]+$"_s);
    if (valid.match(name).hasMatch() && !uses.contains(name))
        uses.insert(name, place);
}

void literals(Uses &uses, QString expr, const QString &place)
{
    // a string that is compared, switched on or used as a key is not a glyph name
    static const QRegularExpression compared(u"(===|!==|==|!=)\\s*\"[^\"]*\"|\\bcase\\s+\"[^\"]*\"|\\[\\s*\"[^\"]*\"\\s*\\]"_s);
    static const QRegularExpression lit(u"\"([^\"]*)\""_s);
    expr.remove(compared);
    for (auto it = lit.globalMatch(expr); it.hasNext();)
        note(uses, it.next().captured(1), place);
}

void scanQml(Uses &uses, const QString &src, const QString &file)
{
    auto place = [&](qsizetype at) { return u"%1:%2"_s.arg(file).arg(src.left(at).count(u'\n') + 1); };
    static const QRegularExpression binding(u"\\b(?:[a-z]\\w*)?[gG]lyph(?:Name)?\\s*:(?!:)\\s*"_s);
    for (auto it = binding.globalMatch(src); it.hasNext();) {
        const auto m = it.next();
        literals(uses, expression(src, m.capturedEnd()), place(m.capturedStart()));
    }
    static const QRegularExpression item(u"\\bGlyph\\s*\\{"_s), name(u"\\bname\\s*:\\s*"_s);
    for (auto it = item.globalMatch(src); it.hasNext();) {
        const auto m = it.next();
        const QString body = block(src, m.capturedStart());
        const auto n = name.match(body);
        if (n.hasMatch())
            literals(uses, expression(body, n.capturedEnd()), place(m.capturedStart()));
    }
    static const QRegularExpression fn(u"\\bfunction\\s+\\w*Glyph\\s*\\("_s);
    for (auto it = fn.globalMatch(src); it.hasNext();) {
        const auto m = it.next();
        literals(uses, block(src, m.capturedEnd()), place(m.capturedStart()));
    }
}

void scanCpp(Uses &uses, const QString &src, const QString &file)
{
    auto place = [&](qsizetype at) { return u"%1:%2"_s.arg(file).arg(src.left(at).count(u'\n') + 1); };
    static const QRegularExpression assigned(u"(?:u\"glyph\"_s\\s*,|\\bglyph\\s*=)\\s*u\"([a-z0-9-]+)\"_s"_s);
    static const QRegularExpression table(u"u\"([a-z0-9-]+)\",\\s*(?:true|false)\\}"_s);
    for (const auto &re : {assigned, table}) {
        if (re == table && !src.contains(u"*glyph;"_s))
            continue;
        for (auto it = re.globalMatch(src); it.hasNext();) {
            const auto m = it.next();
            note(uses, m.captured(1), place(m.capturedStart()));
        }
    }
    // a definition ("QString Class::bandGlyph(int band) {"), not a call
    static const QRegularExpression fn(u"^[\\w:<>]+\\s+[\\w:]*Glyph\\([^;{)]*\\)\\s*(?:const\\s*)?\\{"_s,
                                       QRegularExpression::MultilineOption), lit(u"u\"([a-z0-9-]+)\"_s"_s);
    for (auto it = fn.globalMatch(src); it.hasNext();) {
        const auto m = it.next();
        const QString body = block(src, m.capturedEnd() - 1);
        for (auto l = lit.globalMatch(body); l.hasNext();)
            note(uses, l.next().captured(1), place(m.capturedStart()));
    }
}

} // namespace

class TstGlyphs : public QObject
{
    Q_OBJECT

    static QVariantMap paths(KitProbe &k)
    {
        auto g = k.make(u"Glyph {}"_s);
        if (!g)
            return {};
        const QVariant v = g->property("paths");
        return v.metaType() == QMetaType::fromType<QJSValue>() ? v.value<QJSValue>().toVariant().toMap() : v.toMap();
    }

private Q_SLOTS:
    void everyNameAnAppUsesExists()
    {
        KitProbe k;
        const QVariantMap known = paths(k);
        QVERIFY(known.size() > 50);

        Uses uses;
        const QDir root(QStringLiteral(APPS_SRC_DIR));
        QDirIterator it(root.absolutePath(), {u"*.qml"_s, u"*.cpp"_s, u"*.h"_s}, QDir::Files, QDirIterator::Subdirectories);
        while (it.hasNext()) {
            const QString path = it.next();
            const QString rel = root.relativeFilePath(path);
            if (rel.contains(u"tests/"_s) || rel.endsWith(u"MIcon.qml"_s))
                continue;
            QFile f(path);
            QVERIFY(f.open(QIODevice::ReadOnly));
            const QString src = stripComments(QString::fromUtf8(f.readAll()));
            if (rel.endsWith(u".qml"_s))
                scanQml(uses, src, rel);
            else
                scanCpp(uses, src, rel);
        }
        // the scanner itself: each way an app names a glyph is found
        for (const char *seen : {"inbox", "compass", "bolt", "play", "user", "check-circle", "chevron-up", "maximize"})
            QVERIFY2(uses.contains(QLatin1String(seen)), seen);
        QVERIFY2(uses.size() > 55, qPrintable(QString::number(uses.size())));

        QStringList missing;
        for (auto u = uses.cbegin(); u != uses.cend(); ++u)
            if (!known.contains(u.key()))
                missing << u"%1 (%2)"_s.arg(u.key(), u.value());
        QVERIFY2(missing.isEmpty(), qPrintable(u"glyph names that do not exist: "_s + missing.join(u", "_s)));
    }

    void sharedNamesDraw_data()
    {
        QTest::addColumn<QString>("name");
        for (const char *n : {"folder", "file", "upload", "image", "calendar", "list", "pin", "repeat",
                              "send", "chevron-left", "stop", "pause", "restart"})
            QTest::newRow(n) << QString::fromLatin1(n);
    }
    void sharedNamesDraw()
    {
        QFETCH(QString, name);
        KitProbe k;
        for (const int size : {14, 16, 24}) {
            auto w = k.window(48, 48, u"Glyph { name: \"%1\"; size: %2; color: \"black\" }"_s.arg(name).arg(size));
            QVERIFY(w);
            const QRect ink = inkRect(w->grabWindow());
            QVERIFY2(ink.width() >= size / 4 && ink.height() >= size / 4, qPrintable(u"nothing drawn at %1"_s.arg(size)));
            QVERIFY2(ink.right() <= size && ink.bottom() <= size, "drawn outside its box");
        }
    }

    void unknownNameDrawsNothingAndSaysSo()
    {
        KitProbe k;
        QTest::ignoreMessage(QtWarningMsg, QRegularExpression(u"no glyph named \"no-such-glyph\""_s));
        auto w = k.window(48, 48, u"Glyph { name: \"no-such-glyph\"; size: 24; color: \"black\" }"_s);
        QVERIFY(w);
        QVERIFY(inkRect(w->grabWindow()).isEmpty());
    }
};

QTEST_MAIN(TstGlyphs)
#include "tst_glyphs.moc"
