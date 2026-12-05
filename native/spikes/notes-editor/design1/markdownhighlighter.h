// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 1: Markdown syntax highlighter for QPlainTextEdit

#ifndef MARKDOWNHIGHLIGHTER_H
#define MARKDOWNHIGHLIGHTER_H

#include <QSyntaxHighlighter>
#include <QTextCharFormat>
#include <QRegularExpression>

class MarkdownHighlighter : public QSyntaxHighlighter
{
    Q_OBJECT

public:
    explicit MarkdownHighlighter(QTextDocument *parent = nullptr);

protected:
    void highlightBlock(const QString &text) override;

private:
    struct HighlightingRule {
        QRegularExpression pattern;
        QTextCharFormat format;
    };
    QVector<HighlightingRule> highlightingRules;

    QRegularExpression commentStartExpression;
    QRegularExpression commentEndExpression;

    QTextCharFormat heading1Format;
    QTextCharFormat heading2Format;
    QTextCharFormat heading3Format;
    QTextCharFormat boldFormat;
    QTextCharFormat italicFormat;
    QTextCharFormat codeFormat;
    QTextCharFormat strikethroughFormat;
    QTextCharFormat linkFormat;
    QTextCharFormat wikiLinkFormat;
    QTextCharFormat taskFormat;
    QTextCharFormat blockquoteFormat;
    QTextCharFormat listFormat;
    QTextCharFormat frontMatterFormat;
    QTextCharFormat syntaxMarkFormat;  // For fading syntax marks
};

#endif // MARKDOWNHIGHLIGHTER_H
