// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 1: Markdown syntax highlighter implementation

#include "markdownhighlighter.h"

MarkdownHighlighter::MarkdownHighlighter(QTextDocument *parent)
    : QSyntaxHighlighter(parent)
{
    // Headings
    heading1Format.setForeground(Qt::darkBlue);
    heading1Format.setFontWeight(QFont::Bold);
    heading1Format.setFontPointSize(18);
    heading1Format.setFontFamilies({QStringLiteral("Monospace")});

    heading2Format.setForeground(Qt::darkBlue);
    heading2Format.setFontWeight(QFont::Bold);
    heading2Format.setFontPointSize(16);
    heading2Format.setFontFamilies({QStringLiteral("Monospace")});

    heading3Format.setForeground(Qt::darkBlue);
    heading3Format.setFontWeight(QFont::Bold);
    heading3Format.setFontPointSize(14);
    heading3Format.setFontFamilies({QStringLiteral("Monospace")});

    // Bold: **text**
    boldFormat.setFontWeight(QFont::Bold);
    boldFormat.setForeground(Qt::black);

    // Italic: *text*
    italicFormat.setFontItalic(true);
    italicFormat.setForeground(Qt::black);

    // Inline code: `code`
    codeFormat.setFontFamilies({QStringLiteral("Monospace")});
    codeFormat.setForeground(Qt::darkGreen);
    codeFormat.setBackground(Qt::lightGray);

    // Strikethrough: ~~text~~
    strikethroughFormat.setFontStrikeOut(true);
    strikethroughFormat.setForeground(Qt::gray);

    // Links: [text](url)
    linkFormat.setForeground(Qt::blue);
    linkFormat.setFontUnderline(true);

    // Wiki links: [[text]]
    wikiLinkFormat.setForeground(Qt::darkMagenta);
    wikiLinkFormat.setFontUnderline(true);

    // Tasks: - [ ] or - [x]
    taskFormat.setForeground(Qt::darkCyan);

    // Blockquotes: >
    blockquoteFormat.setForeground(Qt::darkGray);
    blockquoteFormat.setFontItalic(true);

    // List items: - or *
    listFormat.setForeground(Qt::darkGray);

    // Front matter: ---
    frontMatterFormat.setForeground(Qt::darkGray);
    frontMatterFormat.setFontItalic(true);

    // Syntax marks (**, *, `, ~~, [[, ]], etc.) - faded
    syntaxMarkFormat.setForeground(QColor(180, 180, 180));

    // Highlighting rules
    // Headings
    highlightingRules.append({QRegularExpression(QStringLiteral("^#{1,3}\\s")), heading1Format});
    highlightingRules.append({QRegularExpression(QStringLiteral("^##\\s")), heading2Format});
    highlightingRules.append({QRegularExpression(QStringLiteral("^###\\s")), heading3Format});

    // Bold: **text** (capture the inner text, but we format the whole match including marks)
    highlightingRules.append({QRegularExpression(QStringLiteral("\\*\\*[^*]+\\*\\*")), boldFormat});
    // Bold syntax marks faded
    highlightingRules.append({QRegularExpression(QStringLiteral("\\*\\*(?=[^*]+\\*\\*)")), syntaxMarkFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("(?<=\\*\\*[^*]*)\\*\\*")), syntaxMarkFormat});

    // Italic: *text* (but not bold)
    highlightingRules.append({QRegularExpression(QStringLiteral("(?<!\\*)\\*[^*]\\*\\*(?!\\*)")), italicFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("(?<!\\*)\\*(?=[^*]\\*\\*(?!\\*))")), syntaxMarkFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("(?<=\\*[^*])\\*(?!\\*)")), syntaxMarkFormat});

    // Inline code: `code`
    highlightingRules.append({QRegularExpression(QStringLiteral("`[^`]+`")), codeFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("`(?=[^`]+`)")), syntaxMarkFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("(?<=`[^`]+)`")), syntaxMarkFormat});

    // Strikethrough: ~~text~~
    highlightingRules.append({QRegularExpression(QStringLiteral("~~[^~]+~~")), strikethroughFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("~~(?=[^~]+~~)")), syntaxMarkFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("(?<=~~[^~]+)~~")), syntaxMarkFormat});

    // Markdown links: [text](url)
    highlightingRules.append({QRegularExpression(QStringLiteral("\\[[^\\]]+\\]\\([^)]+\\)")), linkFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("\\[|\\]\\(|\\)")), syntaxMarkFormat});

    // Wiki links: [[text]]
    highlightingRules.append({QRegularExpression(QStringLiteral("\\[\\[[^\\]]+\\]\\]")), wikiLinkFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("\\[\\[|\\]\\]")), syntaxMarkFormat});

    // Tasks: - [ ] or - [x]
    highlightingRules.append({QRegularExpression(QStringLiteral("^\\s*[-*]\\s+\\[[ xX]\\]")), taskFormat});
    highlightingRules.append({QRegularExpression(QStringLiteral("\\[\\s*[ xX]\\s*\\]")), syntaxMarkFormat});

    // Blockquotes: >
    highlightingRules.append({QRegularExpression(QStringLiteral("^\\s*>")), blockquoteFormat});

    // List items: - or *
    highlightingRules.append({QRegularExpression(QStringLiteral("^\\s*[-*]\\s+")), listFormat});

    // Front matter delimiter
    highlightingRules.append({QRegularExpression(QStringLiteral("^---$")), frontMatterFormat});
}

void MarkdownHighlighter::highlightBlock(const QString &text)
{
    // Apply all highlighting rules
    for (const HighlightingRule &rule : highlightingRules) {
        QRegularExpressionMatchIterator matchIterator = rule.pattern.globalMatch(text);
        while (matchIterator.hasNext()) {
            QRegularExpressionMatch match = matchIterator.next();
            setFormat(match.capturedStart(), match.capturedLength(), rule.format);
        }
    }

    // Fade syntax marks on lines where cursor is not (handled by the editor via cursor position)
    // This would be enhanced in the editor to track cursor line
}