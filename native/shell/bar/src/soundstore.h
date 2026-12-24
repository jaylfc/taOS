// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QJsonObject>
#include <QObject>
#include <QStringList>
#include <QVariantMap>
#include <QVector>

// The things a person can have a sound for. `fd` is the freedesktop sound name, so any installed sound theme
// (for example Debian's sound-theme-freedesktop) can carry it.
struct SoundEventDef {
    const char *id;
    const char *fd;
    const char *title;
};
namespace SoundEvents {
const QVector<SoundEventDef> &all();
const SoundEventDef *find(const QString &id);
}  // namespace SoundEvents

// The person's own choices, and only those: a key that was never set is absent, so a theme's default can apply
// and a later theme switch can change it. Stored in $XDG_CONFIG_HOME/taos/sounds.json.
class SoundSettings : public QObject {
    Q_OBJECT
public:
    explicit SoundSettings(const QString &path = QString(), QObject *parent = nullptr);
    static QString defaultPath();
    QString path() const { return m_path; }

    // Keys: theme, alert, alertVolume (0..100), volumeFeedback, allowOnLock, respectDnd, event.<id> (bool).
    static bool validKey(const QString &key);
    bool isSet(const QString &key) const { return m_obj.contains(key); }
    QString text(const QString &key, const QString &fallback) const;
    int number(const QString &key, int fallback) const;
    bool flag(const QString &key, bool fallback) const;
    // Validates, writes the file (atomically) and returns an error text, or an empty string on success.
    QString set(const QString &key, const QString &value);
    QString unset(const QString &key);
    QString reset();  // forget every choice
    QString reload();

    // Effective values.
    QString theme() const { return text(QStringLiteral("theme"), QStringLiteral("taos")); }
    int alertVolume() const { return number(QStringLiteral("alertVolume"), 70); }
    bool volumeFeedback() const { return flag(QStringLiteral("volumeFeedback"), true); }
    bool allowOnLock() const { return flag(QStringLiteral("allowOnLock"), false); }
    bool respectDnd() const { return flag(QStringLiteral("respectDnd"), true); }
    bool eventEnabled(const QString &id) const { return flag(QStringLiteral("event.") + id, true); }

signals:
    void changed();

private:
    QString save();
    QString m_path;
    QJsonObject m_obj;
    QFileSystemWatcher m_watch;
};

struct SoundTheme {
    QString id, name, comment, defaultAlert, dir;
    QStringList inherits;
};
struct AlertInfo {
    QString id, name, kind, path;  // kind: builtin, theme, imported
};

class SoundCatalog {
public:
    // `roots`: directories that hold a `sounds/` folder, nearest first. Empty: the real ones (TAOS_SOUNDS_ROOT, XDG).
    explicit SoundCatalog(const QStringList &roots = QStringList(), const QString &dataHome = QString(), const QString &cacheHome = QString());
    QList<SoundTheme> themes() const;
    bool theme(const QString &id, SoundTheme *out) const;
    // The file a theme (or the themes it inherits from) has for a freedesktop name; empty if none.
    QString findEvent(const QString &themeId, const QString &fdName) const;
    QList<AlertInfo> alerts(const QString &themeId) const;
    QString alertPath(const QString &themeId, const QString &alertId) const;
    QString importedDir() const;

    // Reads a sound for playing: WAV directly, other formats through the sandboxed decoder (the result is cached).
    bool load(const QString &path, QVector<qint16> *pcm, QString *error) const;
    // Copies a person's file in: size and length limits, decoded in the sandbox. Returns the new alert id.
    QString import(const QString &srcPath, QString *error) const;
    QString removeImported(const QString &id) const;  // error text or empty

    static constexpr qint64 kMaxImportBytes = 5 * 1024 * 1024;
    static constexpr int kMaxImportMs = 5000;
    static constexpr int kMinImportMs = 50;

private:
    QStringList m_roots;
    QString m_dataHome, m_cacheHome;
};

// The sandboxed decoder: ffmpeg with no network, no new privileges, memory and time limits, output on a pipe.
namespace SoundDecode {
// The command line used (public so the tests can check the walls are there).
QStringList argv(const QString &ffmpeg, const QString &input, int maxSeconds);
bool available(QString *why = nullptr);
bool decode(const QString &inputPath, QVector<qint16> *pcm, int maxMs, QString *error);
}  // namespace SoundDecode
