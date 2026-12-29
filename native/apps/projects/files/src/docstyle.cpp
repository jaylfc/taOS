// SPDX-License-Identifier: AGPL-3.0-or-later
#include "docstyle.h"

#include <QTextBlock>
#include <QTextCursor>
#include <QTextDocumentFragment>
#include <QTextList>
#include <QTextTable>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
constexpr int kIndent = 24;

bool isCode(const QTextBlock &b)
{
    return b.blockFormat().hasProperty(QTextFormat::BlockCodeFence)
           || b.blockFormat().hasProperty(QTextFormat::BlockCodeLanguage) || b.blockFormat().nonBreakableLines();
}

// Every picture becomes the words that stood for it. A picture left in would be fetched by the view.
void removePictures(QTextDocument &doc)
{
    struct Spot { int position, length; QString words; };
    QList<Spot> spots;
    for (QTextBlock b = doc.begin(); b.isValid(); b = b.next()) {
        for (auto it = b.begin(); !it.atEnd(); ++it) {
            const QTextFragment f = it.fragment();
            if (!f.charFormat().isImageFormat())
                continue;
            const QTextImageFormat img = f.charFormat().toImageFormat();
            QString words = img.property(QTextFormat::ImageAltText).toString();
            if (words.isEmpty())
                words = img.property(QTextFormat::ImageTitle).toString();
            spots.append({f.position(), f.length(), words.isEmpty() ? u"picture"_s : words});
        }
    }
    for (int i = int(spots.size()) - 1; i >= 0; --i) {   // from the end: the earlier places stay where they are
        QTextCursor c(&doc);
        c.setPosition(spots.at(i).position);
        c.setPosition(spots.at(i).position + spots.at(i).length, QTextCursor::KeepAnchor);
        QTextCharFormat plain = c.charFormat();
        QTextCharFormat words;
        words.setFontItalic(true);
        if (plain.isAnchor()) {
            words.setAnchor(true);
            words.setAnchorHref(plain.anchorHref());
        }
        c.insertText(spots.at(i).words, words);
    }
}

void styleLinks(QTextDocument &doc, const DocStyle &s)
{
    struct Span { int position, length; };
    QList<Span> spans;
    for (QTextBlock b = doc.begin(); b.isValid(); b = b.next())
        for (auto it = b.begin(); !it.atEnd(); ++it)
            if (it.fragment().charFormat().isAnchor())
                spans.append({it.fragment().position(), it.fragment().length()});
    for (const Span &span : std::as_const(spans)) {
        QTextCursor c(&doc);
        c.setPosition(span.position);
        c.setPosition(span.position + span.length, QTextCursor::KeepAnchor);
        QTextCharFormat f;
        f.setForeground(s.link);
        f.setFontUnderline(true);
        c.mergeCharFormat(f);
    }
}

constexpr int kTask = QTextFormat::UserProperty + 1;
bool isTask(const QTextBlock &b) { return b.blockFormat().boolProperty(kTask); }

// Qt draws a ticked task as a crossed box. Tasks become lines of their own with a ticked or empty box.
void writeTasks(QTextDocument &doc)
{
    QList<int> tasks;
    for (QTextBlock b = doc.begin(); b.isValid(); b = b.next())
        if (b.textList() && b.blockFormat().marker() != QTextBlockFormat::MarkerType::NoMarker)
            tasks << b.blockNumber();
    for (int i = int(tasks.size()) - 1; i >= 0; --i) {
        const QTextBlock b = doc.findBlockByNumber(tasks.at(i));
        const bool done = b.blockFormat().marker() == QTextBlockFormat::MarkerType::Checked;
        const int depth = qMax(1, b.textList()->format().indent());
        b.textList()->remove(b);
        QTextCursor c(b);
        QTextBlockFormat f = c.blockFormat();
        f.clearProperty(QTextFormat::BlockMarker);
        f.setIndent(0);
        f.setLeftMargin((depth - 1) * kIndent + 8);
        f.setProperty(kTask, true);
        c.setBlockFormat(f);
        QTextCharFormat box;
        c.insertText(done ? u"\u2611\uFE0E\u2002"_s : u"\u2610\uFE0E\u2002"_s, box);
    }
}

// A ground behind each run of code: a frame, which the view does paint.
void boxCode(QTextDocument &doc, const DocStyle &s)
{
    QList<QPair<int, int>> runs;
    for (QTextBlock b = doc.begin(); b.isValid(); b = b.next()) {
        if (!isCode(b) || QTextCursor(b).currentTable())
            continue;
        const int end = b.position() + b.length() - 1;
        if (b.previous().isValid() && isCode(b.previous()) && !runs.isEmpty())
            runs.last().second = end;
        else
            runs.append({b.position(), end});
    }
    QTextFrameFormat f;
    f.setBackground(s.codeGround);
    f.setBorder(0);
    f.setPadding(10);
    f.setTopMargin(0);
    f.setBottomMargin(0);
    for (int i = int(runs.size()) - 1; i >= 0; --i) {
        QTextCursor c(&doc);
        c.setPosition(runs.at(i).first);
        c.setPosition(runs.at(i).second, QTextCursor::KeepAnchor);
        const QTextFrame *box = c.insertFrame(f);
        // a frame has a block of its own before and after it: empty ones would stand as blank lines
        for (const int at : {box->firstPosition() - 1, box->lastPosition() + 1}) {
            QTextCursor edge(&doc);
            edge.setPosition(at);
            if (edge.block().length() > 1)
                continue;
            QTextBlockFormat thin;
            thin.setLineHeight(4, QTextBlockFormat::FixedHeight);
            edge.setBlockFormat(thin);
        }
    }
}

void styleBlock(QTextCursor &c, const DocStyle &s)
{
    const QTextBlock b = c.block();
    QTextBlockFormat block = b.blockFormat();
    const int level = block.headingLevel();
    const bool code = isCode(b);
    const int quote = block.intProperty(QTextFormat::BlockQuoteLevel);
    const bool inCell = c.currentTable() != nullptr;
    if (!b.textList())
        block.clearProperty(QTextFormat::BlockMarker);   // Qt leaves a task box mark on everything after a task list
    QTextCharFormat chars;
    if (level > 0) {
        static const int sizes[] = {24, 20, 17, 15, 14, 13};
        chars.setProperty(QTextFormat::FontPixelSize, sizes[qBound(1, level, 6) - 1]);
        chars.setFontWeight(QFont::DemiBold);
        block.setTopMargin(b.blockNumber() == 0 ? 0 : level < 3 ? 20 : 14);
        block.setBottomMargin(8);
    } else if (code) {
        block.setNonBreakableLines(false);   // long lines wrap: the page never scrolls sideways
        block.clearBackground();   // the view paints no block background: boxCode() draws the ground
        block.setLeftMargin(0);
        block.setRightMargin(0);
        block.setTextIndent(0);
        block.setTopMargin(0);
        block.setBottomMargin(0);
        chars.setFontFamilies({s.mono});
        chars.setProperty(QTextFormat::FontPixelSize, 13);
    } else if (block.boolProperty(kTask)) {
        block.setBottomMargin(isTask(b.next()) ? 4 : 12);
    } else if (inCell) {
        block.setBottomMargin(0);
    } else {
        block.setLineHeight(130, QTextBlockFormat::ProportionalHeight);
        block.setBottomMargin(b.textList() ? 4 : 10);
        if (b.textList() && (!b.next().isValid() || !b.next().textList()))
            block.setBottomMargin(12);
    }
    if (quote > 0) {
        block.setLeftMargin(18 * quote);
        chars.setForeground(s.secondary);
    }
    c.setBlockFormat(block);
    // fragment by fragment: the parser's size step on a heading outranks any pixel size and can only be cleared
    struct Span { int position, length; QTextCharFormat format; };
    QList<Span> spans;
    for (auto it = c.block().begin(); !it.atEnd(); ++it)
        spans.append({it.fragment().position(), it.fragment().length(), it.fragment().charFormat()});
    for (Span &span : spans) {
        if (level > 0)
            span.format.clearProperty(QTextFormat::FontSizeAdjustment);
        span.format.merge(chars);
        QTextCursor run(c.document());
        run.setPosition(span.position);
        run.setPosition(span.position + span.length, QTextCursor::KeepAnchor);
        run.setCharFormat(span.format);
    }
}

void styleTables(QTextFrame *frame, const DocStyle &s)
{
    for (QTextFrame *child : frame->childFrames()) {
        if (auto *table = qobject_cast<QTextTable *>(child)) {
            QTextTableFormat f = table->format();
            f.setBorder(1);
            f.setBorderBrush(s.line);
            f.setBorderStyle(QTextFrameFormat::BorderStyle_Solid);
            f.setBorderCollapse(true);
            f.setCellSpacing(0);
            f.setCellPadding(6);
            f.setTopMargin(4);
            f.setBottomMargin(14);
            table->setFormat(f);
        }
        styleTables(child, s);
    }
}

// A diagram is shown as its source, and says so.
void labelDiagrams(QTextDocument &doc, const DocStyle &s)
{
    QList<int> starts;
    for (QTextBlock b = doc.begin(); b.isValid(); b = b.next()) {
        const auto diagram = [](const QTextBlock &x) {
            return x.blockFormat().stringProperty(QTextFormat::BlockCodeLanguage).compare("mermaid"_L1, Qt::CaseInsensitive) == 0;
        };
        if (diagram(b) && !diagram(b.previous()))
            starts << b.position();
    }
    for (int i = int(starts.size()) - 1; i >= 0; --i) {
        QTextCursor c(&doc);
        c.setPosition(starts.at(i));
        const QTextBlockFormat code = c.blockFormat();
        const QTextCharFormat codeChars = c.blockCharFormat();
        c.insertBlock(code, codeChars);
        c.movePosition(QTextCursor::PreviousBlock);
        QTextBlockFormat label;
        label.setBottomMargin(2);
        c.setBlockFormat(label);
        QTextCharFormat words;
        words.setForeground(s.secondary);
        words.setProperty(QTextFormat::FontPixelSize, 12);
        c.insertText(u"Diagram source"_s, words);
    }
}
} // namespace

QVariantList renderDocument(QTextDocument *view, const QString &source, bool markdown, const DocStyle &style)
{
    view->setUndoRedoEnabled(false);
    view->setDocumentMargin(0);
    view->setIndentWidth(kIndent);
    view->clear();
    if (!markdown) {
        // as it is written: nothing in it is read as anything
        QTextCharFormat chars;
        chars.setFontFamilies({style.mono});
        chars.setProperty(QTextFormat::FontPixelSize, 13);
        chars.setForeground(style.text);
        QTextCursor(view).insertText(source, chars);
        return {};
    }
    // Built aside: nothing lays this document out, so nothing in it is loaded while pictures are still there.
    QTextDocument draft;
    draft.setUndoRedoEnabled(false);
    draft.setMarkdown(source, QTextDocument::MarkdownFeatures(QTextDocument::MarkdownDialectGitHub) | QTextDocument::MarkdownNoHTML);
    removePictures(draft);
    writeTasks(draft);
    labelDiagrams(draft, style);
    styleLinks(draft, style);
    for (QTextBlock b = draft.begin(); b.isValid(); b = b.next()) {
        QTextCursor c(b);
        styleBlock(c, style);
    }
    styleTables(draft.rootFrame(), style);

    QTextCursor into(view);
    into.insertFragment(QTextDocumentFragment(&draft));
    // the first block of a fragment takes the format of the block it lands in: give it its own back
    QTextCursor first(view);
    if (!first.currentTable() && draft.begin().isValid())
        first.setBlockFormat(draft.begin().blockFormat());
    boxCode(*view, style);

    QVariantList headings;
    for (QTextBlock b = view->begin(); b.isValid(); b = b.next()) {
        const int level = b.blockFormat().headingLevel();
        if (level > 0 && !b.text().trimmed().isEmpty())
            headings << QVariantMap{{u"text"_s, b.text().trimmed()}, {u"level"_s, level}, {u"position"_s, b.position()}};
    }
    return headings;
}

} // namespace Taos::ProjectsApp
