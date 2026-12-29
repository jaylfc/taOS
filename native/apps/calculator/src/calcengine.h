// SPDX-License-Identifier: AGPL-3.0-or-later
// What the Calculator shows and what its keys do. QML only presents this.
#pragma once
#include <QObject>
#include <QVariantList>
#include <qqmlintegration.h>

namespace Taos::Apps {

class CalcEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString expression READ expression NOTIFY changed)
    Q_PROPERTY(QString result READ result NOTIFY changed)
    Q_PROPERTY(bool done READ done NOTIFY changed)     // a result or an error is showing
    Q_PROPERTY(bool failed READ failed NOTIFY changed) // the result line says what went wrong
    Q_PROPERTY(QString notice READ notice NOTIFY changed)
    Q_PROPERTY(QVariantList history READ history NOTIFY historyChanged) // newest first, this session only

public:
    using QObject::QObject;

    QString expression() const { return m_expression; }
    QString result() const { return m_result; }
    bool done() const { return m_done; }
    bool failed() const { return m_failed; }
    QString notice() const { return m_notice; }
    QVariantList history() const { return m_history; }

    /// One key: 0-9 . + - * / = % C (clear) B (backspace) N (plus or minus).
    Q_INVOKABLE void press(const QString &key);
    /// The keys one after another, as given on the command line.
    Q_INVOKABLE void run(const QString &keys);
    Q_INVOKABLE void paste(const QString &text);
    Q_INVOKABLE void pasteClipboard();
    /// Puts the result on the clipboard, or the calculation when there is none.
    Q_INVOKABLE void copy();
    Q_INVOKABLE void copyText(const QString &text);
    Q_INVOKABLE void useHistory(int index);
    Q_INVOKABLE void removeHistory(int index);
    Q_INVOKABLE void clearHistory();

Q_SIGNALS:
    void changed();
    void historyChanged();
    /// Words for a screen reader, sent once when something is worked out or refused.
    void announce(const QString &words);

private:
    void digit(QChar d);
    void point();
    void op(QChar o);
    void backspace();
    void negate();
    void percent();
    void equals();
    void clear();
    void insert(const QString &text);
    void fail(const QString &words);

    QString m_expression = QStringLiteral("0");
    QString m_result;
    QString m_notice;
    bool m_done = false;
    bool m_failed = false;
    QVariantList m_history;
};

} // namespace Taos::Apps
