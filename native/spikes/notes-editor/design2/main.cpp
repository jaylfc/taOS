// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 2: List of blocks with rendered markdown
// Measures: key-to-paint latency, open time, memory, selection, IME, a11y

#include <QApplication>
#include <QListView>
#include <QFile>
#include <QTextStream>
#include <QElapsedTimer>
#include <QDebug>
#include <QKeyEvent>
#include <QTimer>
#include <QVBoxLayout>
#include <QLabel>
#include <QPushButton>
#include <QWidget>
#include <QScreen>
#include <QGuiApplication>
#include <QAccessible>
#include <QInputMethod>
#include <QStyle>
#include <QDateTime>
#include <QRandomGenerator>
#include <QStandardItemModel>
#include <QAbstractItemView>
#include <QScrollBar>
#include <cstdio>
#include <cstdlib>

#include "blockmodel.h"
#include "blockdelegate.h"

class MeasuringListView : public QListView
{
    Q_OBJECT

public:
    MeasuringListView(QWidget *parent = nullptr) : QListView(parent)
    {
        setItemDelegate(new BlockDelegate(this));
        setUniformItemSizes(false);
        setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
        setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        setSelectionMode(QAbstractItemView::ExtendedSelection);
        setMouseTracking(true);
    }

protected:
    void keyPressEvent(QKeyEvent *event) override
    {
        m_keyTimer.start();
        QListView::keyPressEvent(event);
    }

    void paintEvent(QPaintEvent *event) override
    {
        if (m_keyTimer.isValid() && m_measuringLatency) {
            qint64 latency = m_keyTimer.nsecsElapsed() / 1000000; // ms
            m_latencies.append(latency);
            m_keyTimer.invalidate();
        }
        QListView::paintEvent(event);
    }

    void inputMethodEvent(QInputMethodEvent *event) override
    {
        m_imeEvents++;
        QListView::inputMethodEvent(event);
    }

    void focusInEvent(QFocusEvent *event) override
    {
        QListView::focusInEvent(event);
        QAccessible::updateAccessibility(new QAccessibleEvent(this, QAccessible::Focus));
    }

    void mousePressEvent(QMouseEvent *event) override
    {
        QListView::mousePressEvent(event);
        // Check if we clicked on an editable block
        QModelIndex index = indexAt(event->pos());
        if (index.isValid()) {
            BlockModel *model = qobject_cast<BlockModel*>(this->model());
            if (model) {
                model->setBlockEditing(index.row(), true);
                edit(index);
            }
        }
    }

public:
    void startLatencyMeasurement() { m_measuringLatency = true; }
    void stopLatencyMeasurement() { m_measuringLatency = false; }

    double averageLatency() const
    {
        if (m_latencies.isEmpty()) return 0.0;
        double sum = 0;
        for (qint64 l : m_latencies) sum += l;
        return sum / m_latencies.size();
    }

    double p95Latency() const
    {
        if (m_latencies.isEmpty()) return 0.0;
        QVector<qint64> sorted = m_latencies;
        std::sort(sorted.begin(), sorted.end());
        int idx = qMin(int(sorted.size() * 0.95), sorted.size() - 1);
        return sorted[idx];
    }

    int imeEventCount() const { return m_imeEvents; }
    void resetMeasurements() { m_latencies.clear(); m_imeEvents = 0; }

private:
    QElapsedTimer m_keyTimer;
    QVector<qint64> m_latencies;
    bool m_measuringLatency = false;
    int m_imeEvents = 0;
};

class SpikeWindow : public QWidget
{
    Q_OBJECT

public:
    SpikeWindow()
    {
        setWindowTitle(QStringLiteral("Notes Editor Spike - Design 2: Block List with Rendered Markdown"));
        resize(1000, 800);

        auto *layout = new QVBoxLayout(this);

        m_statusLabel = new QLabel(QStringLiteral("Loading note..."));
        m_statusLabel->setStyleSheet(QStringLiteral("font-family: Monospace; font-size: 11px; padding: 8px; background: #f0f0f0;"));
        layout->addWidget(m_statusLabel);

        m_listView = new MeasuringListView(this);
        m_model = new BlockModel(this);
        m_listView->setModel(m_model);
        layout->addWidget(m_listView, 1);

        auto *buttonLayout = new QHBoxLayout();
        m_measureBtn = new QPushButton(QStringLiteral("Start Latency Measurement"));
        m_measureBtn->setCheckable(true);
        connect(m_measureBtn, &QPushButton::toggled, this, [this](bool checked) {
            if (checked) {
                m_listView->startLatencyMeasurement();
                m_measureBtn->setText(QStringLiteral("Stop Latency Measurement"));
            } else {
                m_listView->stopLatencyMeasurement();
                m_measureBtn->setText(QStringLiteral("Start Latency Measurement"));
                reportLatency();
            }
        });
        buttonLayout->addWidget(m_measureBtn);

        m_selectionBtn = new QPushButton(QStringLiteral("Test Selection"));
        connect(m_selectionBtn, &QPushButton::clicked, this, &SpikeWindow::testSelection);
        buttonLayout->addWidget(m_selectionBtn);

        m_imeBtn = new QPushButton(QStringLiteral("Test IME"));
        connect(m_imeBtn, &QPushButton::clicked, this, &SpikeWindow::testIME);
        buttonLayout->addWidget(m_imeBtn);

        m_a11yBtn = new QPushButton(QStringLiteral("Test Accessibility"));
        connect(m_a11yBtn, &QPushButton::clicked, this, &SpikeWindow::testAccessibility);
        buttonLayout->addWidget(m_a11yBtn);

        m_memoryBtn = new QPushButton(QStringLiteral("Report Memory"));
        connect(m_memoryBtn, &QPushButton::clicked, this, &SpikeWindow::reportMemory);
        buttonLayout->addWidget(m_memoryBtn);

        m_blockCountBtn = new QPushButton(QStringLiteral("Report Block Count"));
        connect(m_blockCountBtn, &QPushButton::clicked, this, &SpikeWindow::reportBlockCount);
        buttonLayout->addWidget(m_blockCountBtn);

        layout->addLayout(buttonLayout);
    }

    void loadNote(const QString &path)
    {
        QElapsedTimer timer;
        timer.start();

        QFile file(path);
        QString content;
        if (file.open(QIODevice::ReadOnly | QIODevice::Text)) {
            QTextStream in(&file);
            in.setEncoding(QStringConverter::Utf8);
            content = in.readAll();
            file.close();
        }

        m_model->loadFromMarkdown(content);

        qint64 openTime = timer.nsecsElapsed() / 1000000; // ms
        m_statusLabel->setText(QString(QStringLiteral("Note loaded in %1 ms. Blocks: %2. Size: %3 KB"))
            .arg(openTime)
            .arg(m_model->rowCount())
            .arg(file.size() / 1024));
    }

private slots:
    void reportLatency()
    {
        double avg = m_listView->averageLatency();
        double p95 = m_listView->p95Latency();
        m_statusLabel->setText(QString(QStringLiteral("Latency: avg=%1ms p95=%2ms (blocks=%3) | IME events: %4"))
            .arg(avg, 0, 'f', 2)
            .arg(p95, 0, 'f', 2)
            .arg(m_model->rowCount())
            .arg(m_listView->imeEventCount()));
        qDebug() << "Design 2 Latency:" << "avg=" << avg << "p95=" << p95 << "blocks=" << m_model->rowCount();
    }

    void testSelection()
    {
        // Test various selection patterns
        QItemSelectionModel *selModel = m_listView->selectionModel();

        // 1. Select multiple blocks
        QModelIndex start = m_model->index(0);
        QModelIndex end = m_model->index(qMin(5, m_model->rowCount() - 1));
        selModel->select(QItemSelection(start, end), QItemSelectionModel::Select);

        // 2. Extend selection
        QModelIndex more = m_model->index(qMin(10, m_model->rowCount() - 1));
        selModel->select(QItemSelection(end, more), QItemSelectionModel::Select | QItemSelectionModel::Rows);

        m_statusLabel->setText(QStringLiteral("Selection test: multi-block selected. Check continuity across blocks."));
    }

    void testIME()
    {
        m_listView->resetMeasurements();

        // Focus on first editable block
        QModelIndex index = m_model->index(0);
        m_listView->setCurrentIndex(index);
        m_listView->edit(index);

        QWidget *editor = m_listView->findChild<QWidget*>();
        if (editor) {
            editor->setFocus();
            QInputMethodEvent event(QStringLiteral("composing text"), {});
            event.setCommitString(QStringLiteral("committed text"));
            QCoreApplication::sendEvent(editor, &event);
        }

        m_statusLabel->setText(QString(QStringLiteral("IME test: composition events received: %1")).arg(m_listView->imeEventCount()));
    }

    void testAccessibility()
    {
        // Query what screen reader would see
        QAccessibleInterface *iface = QAccessible::queryAccessibleInterface(m_listView);
        QString report;

        if (iface) {
            report += QString(QStringLiteral("Role: %1\n")).arg(iface->role());
            report += QString(QStringLiteral("Name: %1\n")).arg(iface->text(QAccessible::Name));
            report += QString(QStringLiteral("State: %1\n")).arg(iface->state().toString());

            // Check child items (blocks)
            for (int i = 0; i < qMin(3, iface->childCount()); ++i) {
                if (QAccessibleInterface *child = iface->child(i)) {
                    report += QString(QStringLiteral("  Block %1: Role=%2, Text=%3\n"))
                        .arg(i)
                        .arg(child->role())
                        .arg(child->text(QAccessible::Text).left(50));
                }
            }
        } else {
            report = QStringLiteral("No accessible interface found");
        }

        m_statusLabel->setText(QStringLiteral("Accessibility test - check console for details"));
        qDebug() << "Design 2 Accessibility:" << report;
    }

    void reportMemory()
    {
        // Linux-specific: read from /proc/self/status
        QFile status(QStringLiteral("/proc/self/status"));
        qint64 vmRSS = 0, vmSize = 0;
        if (status.open(QIODevice::ReadOnly | QIODevice::Text)) {
            QTextStream in(&status);
            while (!in.atEnd()) {
                QString line = in.readLine();
                if (line.startsWith(QStringLiteral("VmRSS:"))) {
                    vmRSS = line.split(QLatin1Char(':')).at(1).trimmed().split(QLatin1Char(' ')).at(0).toLongLong();
                } else if (line.startsWith(QStringLiteral("VmSize:"))) {
                    vmSize = line.split(QLatin1Char(':')).at(1).trimmed().split(QLatin1Char(' ')).at(0).toLongLong();
                }
            }
        }
        m_statusLabel->setText(QString(QStringLiteral("Memory: RSS=%1 MB, VmSize=%2 MB")).arg(vmRSS/1024.0, 0, 'f', 1).arg(vmSize/1024.0, 0, 'f', 1));
        qDebug() << "Design 2 Memory:" << "RSS=" << vmRSS/1024.0 << "MB" << "VmSize=" << vmSize/1024.0 << "MB";
    }

    void reportBlockCount()
    {
        m_statusLabel->setText(QString(QStringLiteral("Total blocks: %1")).arg(m_model->rowCount()));
    }

private:
    MeasuringListView *m_listView;
    BlockModel *m_model;
    QLabel *m_statusLabel;
    QPushButton *m_measureBtn;
    QPushButton *m_selectionBtn;
    QPushButton *m_imeBtn;
    QPushButton *m_a11yBtn;
    QPushButton *m_memoryBtn;
    QPushButton *m_blockCountBtn;
};

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("notes-spike-design2"));
    app.setOrganizationName(QStringLiteral("taOS"));

    SpikeWindow window;
    window.show();

    // Load test note
    QString notePath = QStringLiteral("test-note-10k.md");
    if (argc > 1) {
        notePath = QString::fromUtf8(argv[1]);
    }
    window.loadNote(notePath);

    return app.exec();
}

#include "main.moc"