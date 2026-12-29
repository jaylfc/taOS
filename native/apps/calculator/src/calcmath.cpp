// SPDX-License-Identifier: AGPL-3.0-or-later
#include "calcmath.h"

#include <QList>
#include <QLocale>
#include <QRegularExpression>
#include <cmath>

using namespace Qt::StringLiterals;

namespace Taos::Apps::Calc {

bool isOperator(QChar c) { return c == Add || c == Sub || c == Mul || c == Div; }

QString lastNumber(const QString &expression)
{
    qsizetype i = expression.size();
    while (i > 0 && !isOperator(expression.at(i - 1)))
        --i;
    return expression.mid(i);
}

static QString numberPattern() { return u"(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?"_s; }

static bool readNumber(const QString &text, double *out)
{
    static const QRegularExpression whole(u"^-?"_s + numberPattern() + u"$"_s);
    if (!whole.match(text).hasMatch())
        return false;
    bool ok = false;
    double v = QLocale::c().toDouble(text, &ok);
    if (!ok && std::fabs(v) < 1) // too small for a double is nothing, as in any calculator
        v = 0;
    else if (!ok)
        v = HUGE_VAL;
    *out = v;
    return true;
}

Value evaluate(const QString &expression)
{
    QList<double> terms; // what is added up
    double term = 0;
    QChar pending = Add; // the sign of the term being built
    QChar factorOp;      // × or ÷ waiting for its right side
    bool zeroDivide = false;
    qsizetype start = 0;
    double sum = 0;
    for (qsizetype i = 0; i <= expression.size(); ++i) {
        if (i < expression.size() && !isOperator(expression.at(i)))
            continue;
        double n = 0;
        if (!readNumber(expression.mid(start, i - start), &n))
            return {Status::Unfinished, 0};
        start = i + 1;
        if (factorOp == Mul) {
            term *= n;
        } else if (factorOp == Div) {
            if (n == 0)
                zeroDivide = true;
            else
                term /= n;
        } else {
            term = n;
        }
        const QChar op = i < expression.size() ? expression.at(i) : QChar();
        if (op == Mul || op == Div) {
            factorOp = op;
            continue;
        }
        factorOp = QChar();
        const double right = pending == Sub ? -term : term;
        const double next = sum + right;
        // what is left of two numbers that cancel is rounding, not a result: 0.1 + 0.2 - 0.3 is 0
        sum = std::fabs(next) < std::max(std::fabs(sum), std::fabs(right)) * 4e-16 ? 0 : next;
        pending = op;
    }
    if (zeroDivide)
        return {Status::DivideByZero, 0};
    if (!std::isfinite(sum))
        return {Status::TooLarge, 0};
    return {Status::Ok, sum};
}

QString format(double number)
{
    if (number == 0 || !std::isfinite(number))
        return u"0"_s;
    // the shortest digits that read back as this number, then rounded half up: the web does exactly this
    const QString sci = QString::number(std::fabs(number), 'e', QLocale::FloatingPointShortest);
    const qsizetype at = sci.indexOf(u'e');
    int exponent = sci.mid(at + 1).toInt();
    QString digits = sci.left(at).remove(u'.');
    constexpr int Significant = 12;
    if (digits.size() > Significant) {
        const bool up = digits.at(Significant) >= u'5';
        digits.truncate(Significant);
        if (up) {
            int i = Significant - 1;
            while (i >= 0 && digits.at(i) == u'9')
                digits[i--] = u'0';
            if (i < 0) {
                digits.prepend(u'1');
                ++exponent;
            } else {
                digits[i] = QChar(digits.at(i).unicode() + 1);
            }
        }
    }
    while (digits.size() > 1 && digits.endsWith(u'0'))
        digits.chop(1);
    QString out;
    if (exponent >= Significant || exponent < -6) {
        out = digits.left(1);
        if (digits.size() > 1)
            out += u'.' + digits.mid(1);
        out += u'e' + QString::number(exponent);
    } else if (exponent < 0) {
        out = u"0."_s + QString(-exponent - 1, u'0') + digits;
    } else if (digits.size() <= exponent + 1) {
        out = digits + QString(exponent + 1 - digits.size(), u'0');
    } else {
        out = digits.left(exponent + 1) + u'.' + digits.mid(exponent + 1);
    }
    return number < 0 ? u'-' + out : out;
}

/// One pasted number, written the way the keys would have written it.
static QString tidyNumber(QString n)
{
    n.replace(u'E', u'e').replace(u"e+"_s, u"e"_s);
    while (n.size() > 1 && n.at(0) == u'0' && n.at(1).isDigit())
        n.remove(0, 1);
    if (n.startsWith(u'.'))
        n.prepend(u'0');
    return n;
}

QString readPaste(const QString &text)
{
    const QString in = text.trimmed();
    if (in.isEmpty() || in.size() > MaxLength)
        return {};
    static const QRegularExpression number(numberPattern());
    static const QString signs = u"+-"_s + Sub;
    QString out;
    qsizetype i = 0;
    const auto skipSpace = [&] {
        while (i < in.size() && in.at(i).isSpace())
            ++i;
    };
    for (;;) {
        skipSpace();
        if (i < in.size() && signs.contains(in.at(i))) {
            if (in.at(i) != u'+')
                out += u'-';
            ++i;
            skipSpace();
        }
        const auto m = number.match(in, i, QRegularExpression::NormalMatch, QRegularExpression::AnchorAtOffsetMatchOption);
        if (!m.hasMatch())
            return {};
        out += tidyNumber(m.captured());
        i = m.capturedEnd();
        skipSpace();
        if (i >= in.size())
            break;
        const QChar c = in.at(i++);
        if (c == u'+')
            out += Add;
        else if (c == u'-' || c == Sub)
            out += Sub;
        else if (c == u'*' || c == u'x' || c == u'X' || c == Mul)
            out += Mul;
        else if (c == u'/' || c == Div)
            out += Div;
        else
            return {};
    }
    return out.size() > MaxLength ? QString() : out;
}

} // namespace Taos::Apps::Calc
