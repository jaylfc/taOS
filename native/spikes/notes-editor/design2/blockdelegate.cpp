// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 2: Block delegate implementation

#include "blockdelegate.h"
#include "blockmodel.h"
#include <QPainter>
#include <QTextDocument>
#include <QTextEdit>
#include <QAbstractTextDocumentLayout>
#include <QStyleOptionViewItem>
#include <QApplication>
#include <QStyle>
#include <QEvent>
#include <QDebug>

class EditorWidget : public QTextEdit
{
    Q_OBJECT
public:
    EditorWidget(QWidget *parent = nullptr) : QTextEdit(parent)
    {
        setFrameStyle(QFrame::NoFrame);
        setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
        setLineWrapMode(QTextEdit::WidgetWidth);
    }

    int inputMethodEventCount = 0;

protected:
    void inputMethodEvent(QInputMethodEvent *event) override
    {
        inputMethodEventCount++;
        QTextEdit::inputMethodEvent(event);
    }

    void focusOutEvent(QFocusEvent *event) override
    {
        QTextEdit::focusOutEvent(event);
        emit editingFinished();
    }

signals:
    void editingFinished();
};

BlockDelegate::BlockDelegate(QObject *parent)
    : QStyledItemDelegate(parent)
{
}

void BlockDelegate::paint(QPainter *painter, const QStyleOptionViewItem &option,
                          const QModelIndex &index) const
{
    QStyleOptionViewItem opt = option;
    initStyleOption(&opt, index);

    // Get the rendered HTML
    QString html = index.data(BlockModel::RenderedHtmlRole).toString();
    bool isEditing = index.data(BlockModel::IsEditingRole).toBool();

    if (isEditing) {
        // Don't paint HTML when editing - the editor widget handles it
        QStyledItemDelegate::paint(painter, opt, index);
        return;
    }

    // Create or reuse a QTextDocument for rendering HTML
    QTextDocument doc;
    doc.setHtml(html);
    doc.setTextWidth(opt.rect.width());
    doc.setDefaultFont(opt.font);

    // Paint background
    if (opt.state & QStyle::State_Selected) {
        painter->fillRect(opt.rect, opt.palette.highlight());
    } else {
        painter->fillRect(opt.rect, opt.palette.base());
    }

    // Paint the document
    painter->save();
    painter->translate(opt.rect.topLeft());
    QAbstractTextDocumentLayout::PaintContext ctx;
    if (opt.state & QStyle::State_Selected) {
        ctx.palette.setColor(QPalette::Text, opt.palette.highlightedText().color());
    }
    doc.documentLayout()->draw(painter, ctx);
    painter->restore();
}

QSize BlockDelegate::sizeHint(const QStyleOptionViewItem &option,
                              const QModelIndex &index) const
{
    QString html = index.data(BlockModel::RenderedHtmlRole).toString();
    bool isEditing = index.data(BlockModel::IsEditingRole).toBool();

    if (isEditing) {
        return QSize(option.rect.width(), 100); // Default editing height
    }

    QTextDocument doc;
    doc.setHtml(html);
    doc.setTextWidth(option.rect.width());
    doc.setDefaultFont(option.font);

    return QSize(option.rect.width(), qMax(int(doc.size().height()), 24));
}

QWidget *BlockDelegate::createEditor(QWidget *parent, const QStyleOptionViewItem &option,
                                     const QModelIndex &index) const
{
    EditorWidget *editor = new EditorWidget(parent);
    editor->setFont(option.font);
    editor->setPlainText(index.data(BlockModel::RawTextRole).toString());

    connect(editor, &EditorWidget::editingFinished, this, [this, editor, index]() {
        emit commitData(editor);
        emit closeEditor(editor);
        emit editingFinished(index);
    });

    emit editingStarted(index);
    return editor;
}

void BlockDelegate::setEditorData(QWidget *editor, const QModelIndex &index) const
{
    EditorWidget *textEdit = qobject_cast<EditorWidget*>(editor);
    if (textEdit) {
        textEdit->setPlainText(index.data(BlockModel::RawTextRole).toString());
    }
}

void BlockDelegate::setModelData(QWidget *editor, QAbstractItemModel *model,
                                 const QModelIndex &index) const
{
    EditorWidget *textEdit = qobject_cast<EditorWidget*>(editor);
    if (textEdit) {
        QString newText = textEdit->toPlainText();
        model->setData(index, newText, BlockModel::RawTextRole);
    }
}

void BlockDelegate::updateEditorGeometry(QWidget *editor, const QStyleOptionViewItem &option,
                                         const QModelIndex &index) const
{
    editor->setGeometry(option.rect);
}

#include "blockdelegate.moc"