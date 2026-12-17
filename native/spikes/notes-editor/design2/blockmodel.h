// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 2: Block model for list of markdown blocks

#ifndef BLOCKMODEL_H
#define BLOCKMODEL_H

#include <QAbstractListModel>
#include <QString>
#include <QVector>
#include <QRegularExpression>

struct MarkdownBlock {
    enum Type {
        Paragraph,
        Heading1,
        Heading2,
        Heading3,
        CodeBlock,
        Blockquote,
        ListItem,
        TaskItem,
        HorizontalRule,
        FrontMatter,
        Empty
    };

    Type type = Paragraph;
    QString rawText;      // Raw markdown
    QString renderedHtml; // Rendered HTML for display
    int lineNumber = 0;   // Starting line in original
    bool isEditing = false;
};

class BlockModel : public QAbstractListModel
{
    Q_OBJECT

public:
    explicit BlockModel(QObject *parent = nullptr);

    enum Roles {
        TypeRole = Qt::UserRole + 1,
        RawTextRole,
        RenderedHtmlRole,
        LineNumberRole,
        IsEditingRole
    };

    int rowCount(const QModelIndex &parent = QModelIndex()) const override;
    QVariant data(const QModelIndex &index, int role = Qt::DisplayRole) const override;
    QHash<int, QByteArray> roleNames() const override;

    void loadFromMarkdown(const QString &markdown);
    QString toMarkdown() const;

    void setBlockEditing(int row, bool editing);
    int blockAtLine(int line) const;

    Q_INVOKABLE QString rawTextAt(int row) const;
    Q_INVOKABLE void setRawTextAt(int row, const QString &text);

private:
    QVector<MarkdownBlock> m_blocks;
    MarkdownBlock parseBlock(const QString &text, int &lineNumber);
    QString renderToHtml(const MarkdownBlock &block) const;
    MarkdownBlock::Type detectBlockType(const QString &line) const;
};

#endif // BLOCKMODEL_H
