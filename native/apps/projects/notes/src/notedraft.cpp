// SPDX-License-Identifier: AGPL-3.0-or-later
#include "notedraft.h"

#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

NoteDraft NoteDraft::of(const QVariantMap &row)
{
    NoteDraft d;
    d.noteId = row.value(u"id"_s).toString();
    d.title = d.openedTitle = row.value(u"title"_s).toString();
    // as the text field gives it back: a note with other line ends or hard spaces is not "changed" by opening it
    QString body = row.value(u"body"_s).toString();
    body.replace(u"\r\n"_s, u"\n"_s);
    for (const char16_t c : {u'\r', u'\u2028', u'\u2029'})
        body.replace(QChar(c), u'\n');
    body.replace(QChar::Nbsp, u' ');
    d.body = d.openedBody = body;
    d.openedUpdatedAt = row.value(u"updatedAt"_s).toDouble();
    return d;
}

void NoteDraft::becomeNew()
{
    noteId.clear();
    openedTitle.clear();
    openedBody.clear();
    openedUpdatedAt = 0;
}

QString notePreview(const QString &body)
{
    // what a line starts with: quote, heading, list and task marks
    static const QRegularExpression start(u"^\\s*(?:>\\s*)*(?:#{1,6}\\s+|(?:[-*+]|\\d+[.)])\\s+(?:\\[[ xX]\\]\\s+)?)?"_s);
    static const QRegularExpression rule(u"^\\s*(?:[-*_=]\\s*){3,}$|^\\s*(?:```|~~~).*$"_s);
    static const QRegularExpression link(u"!?\\[([^\\]]*)\\]\\([^)]*\\)"_s);
    static const QRegularExpression code(u"`+([^`]+)`+"_s);
    // marks in pairs around words only, so 2 * 3 and snake_case stay as they are
    static const QRegularExpression strong(u"(\\*\\*|__|~~)(?=\\S)(.+?)(?<=\\S)\\1"_s);
    static const QRegularExpression soft(u"(?<![\\w*])([*_])(?=[^\\s*_])(.+?)(?<=[^\\s*_])\\1(?![\\w*])"_s);
    QString text = body;
    text.replace(u"\r\n"_s, u"\n"_s);
    text.replace(u'\r', u'\n');
    const QStringList lines = text.split(u'\n');
    for (QString line : lines) {
        if (rule.match(line).hasMatch())
            continue;
        line.remove(start);
        line.replace(link, u"\\1"_s);
        line.replace(code, u"\\1"_s);
        line.replace(strong, u"\\2"_s);
        line.replace(soft, u"\\2"_s);
        line = line.trimmed();
        if (!line.isEmpty())
            return line.left(140);
    }
    return {};
}

} // namespace Taos::ProjectsApp
