// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 2: Block model implementation

#include "blockmodel.h"
#include <QTextDocument>
#include <QDebug>

BlockModel::BlockModel(QObject *parent)
    : QAbstractListModel(parent)
{
}

int BlockModel::rowCount(const QModelIndex &parent) const
{
    Q_UNUSED(parent);
    return m_blocks.size();
}

QVariant BlockModel::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() >= m_blocks.size())
        return QVariant();

    const MarkdownBlock &block = m_blocks[index.row()];

    switch (role) {
    case TypeRole:
        return static_cast<int>(block.type);
    case RawTextRole:
        return block.rawText;
    case RenderedHtmlRole:
        return block.renderedHtml;
    case LineNumberRole:
        return block.lineNumber;
    case IsEditingRole:
        return block.isEditing;
    default:
        return QVariant();
    }
}

QHash<int, QByteArray> BlockModel::roleNames() const
{
    return {
        {TypeRole, "type"},
        {RawTextRole, "rawText"},
        {RenderedHtmlRole, "renderedHtml"},
        {LineNumberRole, "lineNumber"},
        {IsEditingRole, "isEditing"}
    };
}

BlockModel::Type BlockModel::detectBlockType(const QString &line) const
{
    QString trimmed = line.trimmed();

    if (trimmed.isEmpty())
        return Empty;

    if (trimmed.startsWith("---") && m_blocks.isEmpty())
        return FrontMatter;

    if (trimmed.startsWith("# "))
        return Heading1;
    if (trimmed.startsWith("## "))
        return Heading2;
    if (trimmed.startsWith("### "))
        return Heading3;

    if (trimmed.startsWith("```"))
        return CodeBlock;

    if (trimmed.startsWith("> "))
        return Blockquote;

    if (trimmed.startsWith("- [ ] ") || trimmed.startsWith("- [x] ") || trimmed.startsWith("- [X] "))
        return TaskItem;

    if (trimmed.startsWith("- ") || trimmed.startsWith("* ") || trimmed.startsWith("+ "))
        return ListItem;

    return Paragraph;
}

MarkdownBlock BlockModel::parseBlock(const QString &text, int &lineNumber)
{
    MarkdownBlock block;
    block.lineNumber = lineNumber;
    block.rawText = text;

    QString trimmed = text.trimmed();

    if (trimmed.isEmpty()) {
        block.type = Empty;
        block.renderedHtml = "<br>";
        return block;
    }

    block.type = detectBlockType(trimmed);

    // Simple markdown to HTML rendering
    QString html = text;

    // Escape HTML
    html.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\"", "&quot;")
        .replace("'", "&#39;");

    // Bold: **text**
    html.replace(QRegularExpression("\\*\\*([^*]+)\\*\\*"), "<strong>\\1</strong>");

    // Italic: *text* (but not bold)
    html.replace(QRegularExpression("(?<!\\*)\\*([^*]+)\\*(?!\\*)"), "<em>\\1</em>");

    // Inline code: `code`
    html.replace(QRegularExpression("`([^`]+)`"), "<code>\\1</code>");

    // Strikethrough: ~~text~~
    html.replace(QRegularExpression("~~([^~]+)~~"), "<del>\\1</del>");

    // Links: [text](url)
    html.replace(QRegularExpression("\\[([^\\]]+)\\]\\(([^)]+)\\)"), "<a href=\"\\2\">\\1</a>");

    // Wiki links: [[text]]
    html.replace(QRegularExpression("\\[\\[([^\\]]+)\\]\\]"), "<a class=\"wiki\" href=\"#\">\\1</a>");

    // Tasks
    if (block.type == TaskItem) {
        bool checked = trimmed.contains("[x]") || trimmed.contains("[X]");
        QString taskText = trimmed.mid(6); // Skip "- [x] "
        html = QString("<input type=\"checkbox\" %1 disabled> %2")
            .arg(checked ? "checked" : "")
            .arg(taskText);
    }

    switch (block.type) {
    case Heading1:
        html = QString("<h1>%1</h1>").arg(html.mid(2).trimmed());
        break;
    case Heading2:
        html = QString("<h2>%1</h2>").arg(html.mid(3).trimmed());
        break;
    case Heading3:
        html = QString("<h3>%1</h3>").arg(html.mid(4).trimmed());
        break;
    case CodeBlock:
        html = QString("<pre><code>%1</code></pre>").arg(text);
        break;
    case Blockquote:
        html = QString("<blockquote>%1</blockquote>").arg(html.mid(2).trimmed());
        break;
    case ListItem:
        html = QString("<li>%1</li>").arg(html.mid(2).trimmed());
        break;
    case FrontMatter:
        html = QString("<div class=\"frontmatter\">%1</div>").arg(html);
        break;
    default:
        html = QString("<p>%1</p>").arg(html);
        break;
    }

    block.renderedHtml = html;
    return block;
}

QString BlockModel::renderToHtml(const MarkdownBlock &block) const
{
    return block.renderedHtml;
}

void BlockModel::loadFromMarkdown(const QString &markdown)
{
    beginResetModel();
    m_blocks.clear();

    QStringList lines = markdown.split('\n');
    int lineNumber = 1;
    int i = 0;

    while (i < lines.size()) {
        QString line = lines[i];

        // Handle code blocks (multi-line)
        if (line.trimmed().startsWith("```")) {
            QStringList codeLines;
            codeLines << line;
            i++;
            while (i < lines.size() && !lines[i].trimmed().startsWith("```")) {
                codeLines << lines[i];
                i++;
            }
            if (i < lines.size()) {
                codeLines << lines[i];
                i++;
            }
            MarkdownBlock block;
            block.type = MarkdownBlock::CodeBlock;
            block.rawText = codeLines.join('\n');
            block.lineNumber = lineNumber;
            block.renderedHtml = QString("<pre><code>%1</code></pre>").arg(block.rawText);
            m_blocks.append(block);
            lineNumber += codeLines.size();
            continue;
        }

        // Handle front matter
        if (line.trimmed() == "---" && m_blocks.isEmpty()) {
            QStringList fmLines;
            fmLines << line;
            i++;
            while (i < lines.size() && lines[i].trimmed() != "---") {
                fmLines << lines[i];
                i++;
            }
            if (i < lines.size()) {
                fmLines << lines[i];
                i++;
            }
            MarkdownBlock block;
            block.type = MarkdownBlock::FrontMatter;
            block.rawText = fmLines.join('\n');
            block.lineNumber = lineNumber;
            block.renderedHtml = QString("<div class=\"frontmatter\"><pre>%1</pre></div>").arg(block.rawText);
            m_blocks.append(block);
            lineNumber += fmLines.size();
            continue;
        }

        // Regular block (single line for now, could be extended for multi-line paragraphs)
        MarkdownBlock block = parseBlock(line, lineNumber);
        m_blocks.append(block);
        lineNumber++;
        i++;
    }

    endResetModel();
}

QString BlockModel::toMarkdown() const
{
    QStringList lines;
    for (const MarkdownBlock &block : m_blocks) {
        lines << block.rawText;
    }
    return lines.join('\n');
}

void BlockModel::setBlockEditing(int row, bool editing)
{
    if (row < 0 || row >= m_blocks.size())
        return;

    if (m_blocks[row].isEditing != editing) {
        m_blocks[row].isEditing = editing;
        emit dataChanged(index(row), index(row), {IsEditingRole, RawTextRole, RenderedHtmlRole});
    }
}

int BlockModel::blockAtLine(int line) const
{
    for (int i = 0; i < m_blocks.size(); ++i) {
        if (m_blocks[i].lineNumber == line)
            return i;
    }
    return -1;
}

QString BlockModel::rawTextAt(int row) const
{
    if (row >= 0 && row < m_blocks.size())
        return m_blocks[row].rawText;
    return QString();
}

void BlockModel::setRawTextAt(int row, const QString &text)
{
    if (row < 0 || row >= m_blocks.size())
        return;

    m_blocks[row].rawText = text;
    m_blocks[row].renderedHtml = renderToHtml(m_blocks[row]);
    emit dataChanged(index(row), index(row), {RawTextRole, RenderedHtmlRole});
}
