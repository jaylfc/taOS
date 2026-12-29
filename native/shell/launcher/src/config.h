// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QMutex>
#include <QString>
#include <QStringList>

namespace taos::search {

// A site searched with a short word: "yt lofi" searches YouTube for "lofi".
struct WebWord {
    QString name;
    QString url;   // http(s) address with {query} exactly once
};

// The launcher's per-person settings, ~/.config/taos/launcher.json:
//   { "mentionAction": "send" | "send_and_open",        default "send"
//     "askCommand": ["some-cli", "{query}"],            optional hand-off command for "Ask taOS"
//     "webSearch": "https://duckduckgo.com/?q={query}",  web search address, {query} exactly once
//     "webWords": { "yt": { "name": "YouTube", "url": "https://...{query}" } } }   short words, added to or replacing the built in ones
// Missing or broken file = defaults. Re-read by load() (the launcher calls it each time it shows).
class LauncherConfig {
public:
    explicit LauncherConfig(const QString &path = defaultPath()) : m_path(path) { load(); }
    static QString defaultPath();
    void load();
    bool mentionOpensChat() const { QMutexLocker l(&m_mu); return m_sendAndOpen; }
    QStringList askCommand() const { QMutexLocker l(&m_mu); return m_ask; }
    QString webSearch() const { QMutexLocker l(&m_mu); return m_web; }
    QHash<QString, WebWord> webWords() const { QMutexLocker l(&m_mu); return m_words; }   // short word (lower case) -> site
    void setMentionOpensChat(bool v) { QMutexLocker l(&m_mu); m_sendAndOpen = v; }   // tests
    void setAskCommand(const QStringList &c) { QMutexLocker l(&m_mu); m_ask = c; }   // tests
private:
    QString m_path;
    mutable QMutex m_mu;
    bool m_sendAndOpen = false;
    QStringList m_ask;
    QString m_web;
    QHash<QString, WebWord> m_words;
};

}  // namespace taos::search
