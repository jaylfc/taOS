// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Turns a document's source into what the view shows: parsed, cleaned of pictures, styled.
#include <QColor>
#include <QTextDocument>
#include <QVariantList>

namespace Taos::ProjectsApp {

struct DocStyle {
    QColor text, secondary, link, codeGround, line;
    QString mono;
};

/// Fill `view` with `source`. Returns the headings [{text, level, position}].
QVariantList renderDocument(QTextDocument *view, const QString &source, bool markdown, const DocStyle &style);

} // namespace Taos::ProjectsApp
