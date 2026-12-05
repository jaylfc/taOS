// SPDX-License-Identifier: AGPL-3.0-or-later
// Generate a 10,000 line test note for the editor spike

#include <QFile>
#include <QTextStream>
#include <QRandomGenerator>
#include <QDateTime>

int main() {
    QFile file("test-note-10k.md");
    if (!file.open(QIODevice::WriteOnly | QIODevice::Text)) {
        return 1;
    }
    QTextStream out(&file);
    out.setEncoding(QStringConverter::Utf8);

    // Write front matter
    out << "---\n";
    out << "title: \"Test Note - 10,000 Lines\"\n";
    out << "created: \"" << QDateTime::currentDateTime().toString(Qt::ISODate) << "\"\n";
    out << "---\n\n";

    // Generate 10,000 lines of varied markdown content
    const QStringList headings = {"# ", "## ", "### "};
    const QStringList formats = {"**bold**", "*italic*", "`code`", "~~strikethrough~~"};
    const QStringList links = {"[[Wiki Link]]", "[Markdown Link](https://example.com)"};
    const QStringList tasks = {"- [ ] Task ", "- [x] Done task "};
    const QStringList codeBlocks = {
        "```cpp\nint main() { return 0; }\n```",
        "```python\ndef hello():\n    print('world')\n```",
        "```rust\nfn main() {\n    println!(\"Hello\");\n}\n```"
    };

    for (int i = 1; i <= 10000; ++i) {
        int type = QRandomGenerator::global()->bounded(7);

        switch (type) {
        case 0: { // Heading
            int level = QRandomGenerator::global()->bounded(3);
            out << headings[level] << "Heading " << i << "\n";
            break;
        }
        case 1: { // Paragraph with formatting
            QString text = QString("This is paragraph %1 with ").arg(i);
            int fmtCount = QRandomGenerator::global()->bounded(4) + 1;
            for (int j = 0; j < fmtCount; ++j) {
                text += formats[QRandomGenerator::global()->bounded(formats.size())] + " ";
            }
            out << text << "\n";
            break;
        }
        case 2: { // Wiki link or markdown link
            out << links[QRandomGenerator::global()->bounded(links.size())] << "\n";
            break;
        }
        case 3: { // Task
            out << tasks[QRandomGenerator::global()->bounded(tasks.size())] << i << "\n";
            break;
        }
        case 4: { // Code block
            out << codeBlocks[QRandomGenerator::global()->bounded(codeBlocks.size())] << "\n";
            break;
        }
        case 5: { // List item
            out << "- List item " << i << " with some content that spans a reasonable length\n";
            break;
        }
        case 6: { // Blockquote
            out << "> Quote block " << i << " with some philosophical text about notes and editing\n";
            break;
        }
        }

        // Add blank line occasionally
        if (i % 50 == 0) {
            out << "\n";
        }
    }

    file.close();
    return 0;
}
