// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 2: Block delegate for rendering and editing

#ifndef BLOCKDELEGATE_H
#define BLOCKDELEGATE_H

#include <QStyledItemDelegate>
#include <QTextEdit>
#include <QTextDocument>
#include <QAbstractTextDocumentLayout>

class BlockDelegate : public QStyledItemDelegate
{
    Q_OBJECT

public:
    explicit BlockDelegate(QObject *parent = nullptr);

    void paint(QPainter *painter, const QStyleOptionViewItem &option,
               const QModelIndex &index) const override;
    QSize sizeHint(const QStyleOptionViewItem &option,
                   const QModelIndex &index) const override;

    QWidget *createEditor(QWidget *parent, const QStyleOptionViewItem &option,
                          const QModelIndex &index) const override;
    void setEditorData(QWidget *editor, const QModelIndex &index) const override;
    void setModelData(QWidget *editor, QAbstractItemModel *model,
                      const QModelIndex &index) const override;
    void updateEditorGeometry(QWidget *editor, const QStyleOptionViewItem &option,
                              const QModelIndex &index) const override;

signals:
    void editingStarted(const QModelIndex &index);
    void editingFinished(const QModelIndex &index);

private:
    mutable QMap<QModelIndex, QTextDocument*> m_documents;
};

#endif // BLOCKDELEGATE_H
