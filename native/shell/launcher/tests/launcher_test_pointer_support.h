// SPDX-License-Identifier: AGPL-3.0-or-later
// What launcher_test_pointer.cpp drives the launcher with: two result providers and an item finder.
#pragma once
#include <QQuickItem>
#include <QSemaphore>

#include "controller.h"

namespace pointertest {

using namespace taos::search;
// Six rows for any word, titled after the word, so every letter typed replaces the whole list.
// Their actions only copy text: nothing is ever started.
class ListProvider : public Provider {
public:
    QString id() const override { return "list"; }
    QString name() const override { return "list"; }
    QList<Result> query(const QString &text, const CancelToken &) override {
        QList<Result> out;
        if (!text.startsWith("q") && !text.startsWith("w") && !text.startsWith("e")) return out;
        for (int i = 0; i < 6; ++i) {
            Result r;
            r.id = QStringLiteral("cmd:%1-%2").arg(text).arg(i);
            r.kind = "command";
            r.title = QStringLiteral("%1-%2").arg(text).arg(i);
            r.score = 1.0 - i * 0.01;
            for (int a = 0; a < 4; ++a) {
                Action act;
                act.id = QStringLiteral("a%1").arg(a);
                act.label = QStringLiteral("Action %1").arg(a);
                act.verb = "copy";
                act.data = r.title + QStringLiteral("/%1").arg(a);
                r.actions << act;
            }
            out << r;
        }
        return out;
    }
};

// Answers only when the test says so: after "w" with one result that outranks everything (all rows move
// down), after "e" with nothing (the same list is delivered again).
class LateProvider : public Provider {
public:
    mutable QSemaphore go;
    QString id() const override { return "late"; }
    QString name() const override { return "late"; }
    int timeBudgetMs() const override { return 20000; }
    QList<Result> query(const QString &text, const CancelToken &token) override {
        if (!text.startsWith("w") && !text.startsWith("e")) return {};
        while (!go.tryAcquire(1, 10))
            if (token.cancelled()) return {};
        if (text.startsWith("e")) return {};
        Result r;
        r.id = "cmd:late";
        r.kind = "command";
        r.title = "late";
        r.score = 2.0;
        Action a;
        a.id = "a0";
        a.label = "Copy";
        a.verb = "copy";
        a.data = "late";
        r.actions << a;
        return { r };
    }
};

template <typename F> QQuickItem *findItem(QQuickItem *at, const F &match) {
    if (!at->isVisible()) return nullptr;
    if (match(at)) return at;
    for (QQuickItem *c : at->childItems())
        if (QQuickItem *hit = findItem(c, match)) return hit;
    return nullptr;
}
bool has(QQuickItem *i, const char *name) { return i->metaObject()->indexOfProperty(name) >= 0; }
}  // namespace pointertest
