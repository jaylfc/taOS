// SPDX-License-Identifier: AGPL-3.0-or-later
// Design 1: Plain-text TextEdit with C++ highlighter
// Measures: key-to-paint latency, open time, memory, selection, IME, a11y

#include <QApplication>
#include <QPlainTextEdit>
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
#include <cstdio>
#include <cstdlib>

#include "markdownhighlighter.h"

class MeasuringTextEdit : public QPlainTextEdit
{
    Q_OBJECT

public:
    MeasuringTextEdit(QWidget *parent = nullptr) : QPlainTextEdit(parent)
    {
        setLineWrapMode(QPlainTextEdit::WidgetWidth);
        setTabStopDistance(4 * fontMetrics().horizontalAdvance(QLatin1Char(' ')));
        setFont(QFont(QStringLiteral("Monospace"), 12));
    }

protected:
    void keyPressEvent(QKeyEvent *event) override
    {
        // Measure key-to-paint latency
        m_keyTimer.start();
        QPlainTextEdit::keyPressEvent(event);
    }

    void paintEvent(QPaintEvent *event) override
    {
        if (m_keyTimer.isValid() && m_measuringLatency) {
            qint64 latency = m_keyTimer.nsecsElapsed() / 1000000; // ms
            m_latencies.append(latency);
            m_keyTimer.invalidate();
        }
        QPlainTextEdit::paintEvent(event);
    }

    void inputMethodEvent(QInputMethodEvent *event) override
    {
        m_imeEvents++;
        QPlainTextEdit::inputMethodEvent(event);
    }

    void focusInEvent(QFocusEvent *event) override
    {
        QPlainTextEdit::focusInEvent(event);
        QAccessible::updateAccessibility(new QAccessibleEvent(this, QAccessible::Focus));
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
        setWindowTitle(QStringLiteral("Notes Editor Spike - Design 1: Plain TextEdit + Highlighter"));
        resize(1000, 800);

        auto *layout = new QVBoxLayout(this);

        m_statusLabel = new QLabel(QStringLiteral("Loading note..."));
        m_statusLabel->setStyleSheet(QStringLiteral("font-family: Monospace; font-size: 11px; padding: 8px; background: #f0f0f0;"));
        layout->addWidget(m_statusLabel);

        m_editor = new MeasuringTextEdit(this);
        m_highlighter = new MarkdownHighlighter(m_editor->document());
        layout->addWidget(m_editor, 1);

        auto *buttonLayout = new QHBoxLayout();
        m_measureBtn = new QPushButton(QStringLiteral("Start Latency Measurement"));
        m_measureBtn->setCheckable(true);
        connect(m_measureBtn, &QPushButton::toggled, this, [this](bool checked) {
            if (checked) {
                m_editor->startLatencyMeasurement();
                m_measureBtn->setText(QStringLiteral("Stop Latency Measurement"));
            } else {
                m_editor->stopLatencyMeasurement();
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

        layout->addLayout(buttonLayout);
    }

    void loadNote(const QString &path)
    {
        QElapsedTimer timer;
        timer.start();

        QFile file(path);
        if (file.open(QIODevice::ReadOnly | QIODevice::Text)) {
            QTextStream in(&file);
            in.setEncoding(QStringConverter::Utf8);
            m_editor->setPlainText(in.readAll());
            file.close();
        }

        qint64 openTime = timer.nsecsElapsed() / 1000000; // ms
        m_statusLabel->setText(QString(QStringLiteral("Note loaded in %1 ms. Lines: %2. Size: %3 KB"))
            .arg(openTime)
            .arg(m_editor->document()->blockCount())
            .arg(file.size() / 1024));
    }

private slots:
    void reportLatency()
    {
        double avg = m_editor->averageLatency();
        double p95 = m_editor->p95Latency();
        m_statusLabel->setText(QString(QStringLiteral("Latency: avg=%1ms p95=%2ms (n=%3) | IME events: %4"))
            .arg(avg, 0, 'f', 2)
            .arg(p95, 0, 'f', 2)
            .arg(m_editor->document()->blockCount())
            .arg(m_editor->imeEventCount()));
        qDebug() << "Design 1 Latency:" << "avg=" << avg << "p95=" << p95 << "samples=" << m_editor->document()->blockCount();
    }

    void testSelection()
    {
        // Test various selection patterns
        QTextCursor cursor = m_editor->textCursor();

        // 1. Character selection
        cursor.movePosition(QTextCursor::Start);
        cursor.movePosition(QTextCursor::Right, QTextCursor::KeepAnchor, 10);

        // 2. Word selection
        cursor.movePosition(QTextCursor::StartOfLine);
        cursor.movePosition(QTextCursor::EndOfLine, QTextCursor::KeepAnchor);

        // 3. Line selection
        cursor.movePosition(QTextCursor::Start);
        cursor.movePosition(QTextCursor::Down, QTextCursor::KeepAnchor, 5);

        // 4. Block selection (paragraph)
        cursor.movePosition(QTextCursor::Start);
        cursor.movePosition(QTextCursor::NextBlock, QTextCursor::KeepAnchor, 3);

        m_editor->setTextCursor(cursor);
        m_statusLabel->setText(QStringLiteral("Selection test: multi-line block selected. Check continuity and marks fading."));
    }

    void testIME()
    {
        // Simulate IME composition
        m_editor->resetMeasurements();
        m_editor->setFocus();

        QInputMethodEvent event(QStringLiteral("composing text"), {});
        event.setCommitString(QStringLiteral("committed text"));
        QCoreApplication::sendEvent(m_editor, &event);

        m_statusLabel->setText(QString(QStringLiteral("IME test: composition events received: %1")).arg(m_editor->imeEventCount()));
    }

    void testAccessibility()
    {
        // Query what screen reader would see
        QAccessibleInterface *iface = QAccessible::queryAccessibleInterface(m_editor);
        QString report;

        if (iface) {
            report += QString(QStringLiteral("Role: %1\n")).arg(iface->role());
            report += QString(QStringLiteral("Name: %1\n")).arg(iface->text(QAccessible::Name));
            report += QString(QStringLiteral("Description: %1\n")).arg(iface->text(QAccessible::Description));
            report += QString(QStringLiteral("State: %1\n")).arg(iface->state().toString());

            // Text interface
            if (QAccessibleTextInterface *textIface = iface->textInterface()) {
                report += QString(QStringLiteral("Text length: %1\n")).arg(textIface->characterCount());
                report += QString(QStringLiteral("First 100 chars: %1\n")).arg(textIface->text(0, 100));
            }
        } else {
            report = QStringLiteral("No accessible interface found");
        }

        m_statusLabel->setText(QStringLiteral("Accessibility test - check console for details"));
        qDebug() << "Design 1 Accessibility:" << report;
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
        qDebug() << "Design 1 Memory:" << "RSS=" << vmRSS/1024.0 << "MB" << "VmSize=" << vmSize/1024.0 << "MB";
    }

private:
    MeasuringTextEdit *m_editor;
    MarkdownHighlighter *m_highlighter;
    QLabel *m_statusLabel;
    QPushButton *m_measureBtn;
    QPushButton *m_selectionBtn;
    QPushButton *m_imeBtn;
    QPushButton *m_a11yBtn;
    QPushButton *m_memoryBtn;
};

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("notes-spike-design1"));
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