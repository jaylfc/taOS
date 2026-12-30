// SPDX-License-Identifier: AGPL-3.0-or-later
#include "calcengine.h"
#include "calcmath.h"

#include <QClipboard>
#include <QCoreApplication>
#include <QGuiApplication>
#include <QQmlEngine>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
constexpr int MaxHistory = 200;
}

void CalcEngine::press(const QString &key)
{
    if (key.size() != 1)
        return;
    m_notice.clear();
    const QChar k = key.at(0);
    if (k >= u'0' && k <= u'9')
        digit(k);
    else if (k == u'.')
        point();
    else if (k == u'+')
        op(Calc::Add);
    else if (k == u'-')
        op(Calc::Sub);
    else if (k == u'*')
        op(Calc::Mul);
    else if (k == u'/')
        op(Calc::Div);
    else if (k == u'=')
        equals();
    else if (k == u'%')
        percent();
    else if (k == u'C')
        clear();
    else if (k == u'B')
        backspace();
    else if (k == u'N')
        negate();
    Q_EMIT changed();
}

void CalcEngine::run(const QString &keys)
{
    for (const QChar k : keys)
        press(QString(k));
}

void CalcEngine::clear()
{
    m_expression = u"0"_s;
    m_result.clear();
    m_done = m_failed = false;
}

void CalcEngine::digit(QChar d)
{
    if (m_done) {
        clear();
        m_expression = d;
        return;
    }
    const QString n = Calc::lastNumber(m_expression);
    if (n.contains(u'e'))
        return;
    if (n == u"0" || n == u"-0") {
        m_expression.back() = d;
    } else if (m_expression.size() < Calc::MaxLength) {
        m_expression += d;
    }
}

void CalcEngine::point()
{
    if (m_done) {
        clear();
        m_expression = u"0."_s;
        return;
    }
    const QString n = Calc::lastNumber(m_expression);
    if (n.contains(u'.') || n.contains(u'e') || m_expression.size() >= Calc::MaxLength - 1)
        return;
    m_expression += n.isEmpty() || n == u"-" ? u"0."_s : u"."_s;
}

void CalcEngine::op(QChar o)
{
    if (m_done) {
        if (!m_failed)
            m_expression = m_result;
        m_result.clear();
        m_done = m_failed = false;
    }
    const QString n = Calc::lastNumber(m_expression);
    if (n.isEmpty() || n == u"-") {
        // after × or ÷ a minus is the sign of the next number
        const QChar last = m_expression.back();
        if (o == Calc::Sub && (last == u'-' || last == Calc::Mul || last == Calc::Div)) {
            if (last != u'-')
                m_expression += u'-';
            return;
        }
        if (n == u"-")
            m_expression.chop(1);
        if (!m_expression.isEmpty() && Calc::isOperator(m_expression.back()))
            m_expression.chop(1);
        if (m_expression.isEmpty())
            m_expression = u"0"_s;
    }
    if (m_expression.size() < Calc::MaxLength)
        m_expression += o;
}

void CalcEngine::backspace()
{
    if (m_done) {
        if (m_failed) { // back to the calculation, to put it right
            m_result.clear();
            m_done = m_failed = false;
        } else {
            clear();
        }
        return;
    }
    const QString n = Calc::lastNumber(m_expression);
    // a number with an exponent was worked out, not typed: it goes as a whole
    m_expression.chop(n.contains(u'e') ? n.size() : 1);
    if (m_expression.isEmpty() || m_expression == u"-")
        m_expression = u"0"_s;
}

void CalcEngine::negate()
{
    if (m_done) {
        if (m_failed || m_result == u"0")
            return;
        m_expression = m_result.startsWith(u'-') ? m_result.mid(1) : u'-' + m_result;
        m_result.clear();
        m_done = false;
        return;
    }
    const QString n = Calc::lastNumber(m_expression);
    const qsizetype at = m_expression.size() - n.size();
    if (n.startsWith(u'-'))
        m_expression.remove(at, 1);
    else if (n != u"0" && m_expression.size() < Calc::MaxLength)
        m_expression.insert(at, u'-');
    if (m_expression.isEmpty())
        m_expression = u"0"_s;
}

void CalcEngine::fail(const QString &words)
{
    m_result = words;
    m_done = m_failed = true;
    Q_EMIT announce(words);
}

static QString wordsFor(Calc::Status s)
{
    return s == Calc::Status::DivideByZero ? QCoreApplication::translate("Calculator", "Cannot divide by zero")
                                           : QCoreApplication::translate("Calculator", "Number too large");
}

void CalcEngine::percent()
{
    if (m_done && m_failed)
        return;
    Calc::Value v = Calc::evaluate(m_done ? m_result : m_expression);
    if (v.status == Calc::Status::Unfinished)
        return;
    if (v.status != Calc::Status::Ok) {
        fail(wordsFor(v.status));
        return;
    }
    m_expression = Calc::format(v.number / 100);
    m_result.clear();
    m_done = false;
}

void CalcEngine::equals()
{
    if (m_done)
        return;
    const Calc::Value v = Calc::evaluate(m_expression);
    if (v.status == Calc::Status::Unfinished)
        return;
    if (v.status != Calc::Status::Ok) {
        fail(wordsFor(v.status));
        return;
    }
    m_result = Calc::format(v.number);
    m_done = true;
    if (std::any_of(m_expression.cbegin(), m_expression.cend(), Calc::isOperator)) { // "5 = 5" is not worth keeping
        m_history.prepend(QVariantMap{{u"expression"_s, m_expression}, {u"result"_s, m_result}});
        if (m_history.size() > MaxHistory)
            m_history.removeLast();
        Q_EMIT historyChanged();
    }
    Q_EMIT announce(QCoreApplication::translate("Calculator", "Result %1").arg(m_result));
}

/// Puts a whole number or calculation where the number being typed is.
bool CalcEngine::insert(const QString &text)
{
    QString base = m_expression;
    QString last = Calc::lastNumber(m_expression);
    if (m_done) {
        base = u"0"_s;
        last = u"0"_s;
    }
    const QString next = base.left(base.size() - last.size()) + text;
    if (next.size() > Calc::MaxLength)
        return false;
    if (m_done) {
        m_result.clear();
        m_done = m_failed = false;
    }
    m_expression = next;
    return true;
}

void CalcEngine::paste(const QString &text)
{
    m_notice.clear();
    const QString read = Calc::readPaste(text);
    if (read.isEmpty()) {
        m_notice = QCoreApplication::translate("Calculator", "Cannot paste that");
        Q_EMIT announce(m_notice);
    } else if (!insert(read)) {
        m_notice = QCoreApplication::translate("Calculator", "Cannot paste that");
        Q_EMIT announce(m_notice);
    }
    Q_EMIT changed();
}

void CalcEngine::pasteClipboard()
{
    if (const QClipboard *c = QGuiApplication::clipboard())
        paste(c->text());
}

void CalcEngine::copy() { copyText(m_done && !m_failed ? m_result : m_expression); }

void CalcEngine::copyText(const QString &text)
{
    if (QClipboard *c = QGuiApplication::clipboard())
        c->setText(text);
}

void CalcEngine::useHistory(int index)
{
    if (index < 0 || index >= m_history.size())
        return;
    m_notice.clear();
    if (!insert(m_history.at(index).toMap().value(u"result"_s).toString())) {
        m_notice = QCoreApplication::translate("Calculator", "Cannot paste that");
        Q_EMIT announce(m_notice);
    }
    Q_EMIT changed();
}

void CalcEngine::removeHistory(int index)
{
    if (index < 0 || index >= m_history.size())
        return;
    m_history.removeAt(index);
    Q_EMIT historyChanged();
}

void CalcEngine::clearHistory()
{
    m_history.clear();
    Q_EMIT historyChanged();
}

static void registerCalculatorQmlTypes()
{
    qmlRegisterType<CalcEngine>("Taos.Data", 1, 0, "CalcEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerCalculatorQmlTypes)

} // namespace Taos::Apps
