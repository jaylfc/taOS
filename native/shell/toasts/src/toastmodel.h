// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The toasts on screen. Sources (taos-notifyd, the controller) add and remove toasts; the model applies the
// person's settings (Do Not Disturb, muted apps, how many at once, how long) and groups them per app: a row is
// the newest toast of one app, with how many more of that app wait under it. What the person does comes out as
// signals the sources turn into answers (an action, a reply, a dismissal or an expiry).
//
// Time comes from a clock that tests replace; tick() is what the timer calls.
#include <QAbstractListModel>
#include <QTimer>
#include <functional>

#include "toast.h"

class ToastSettings;

class ToastModel : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ rowCount NOTIFY countChanged)
    Q_PROPERTY(int hiddenCount READ hiddenCount NOTIFY countChanged)
    Q_PROPERTY(int suppressedCount READ suppressedCount NOTIFY suppressedChanged)
public:
    enum Role {
        KeyRole = Qt::UserRole + 1, SourceRole, AppRole, AppKeyRole, IconRole, SummaryRole, BodyRole, LocationRole,
        UrgencyRole, CriticalRole, ActionsRole, HasDefaultRole, InlineReplyRole, ReplyPlaceholderRole, StackCountRole,
        OpenReplyRole, BusyRole, ApproveKeyRole, RejectKeyRole, DecisionRole, ErrorRole, PostedAtRole
    };
    static constexpr int kMaxButtons = 3;

    explicit ToastModel(ToastSettings *settings, QObject *parent = nullptr);
    void setClock(std::function<qint64()> clock) { m_clock = std::move(clock); }

    int rowCount(const QModelIndex &parent = {}) const override;
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    /// Add, or replace in place when the key is already there. Returns what the settings decided.
    Verdict add(const Toast &t);
    /// The source says it is gone (closed by the app, answered elsewhere). No signal back.
    void remove(const QString &key);
    /// Drop every toast of one source (it restarted and will send its live set again).
    void clearSource(const QString &source);
    bool contains(const QString &key) const;
    Toast toast(const QString &key) const;
    /// Pin a specific notification (by notifyd id) so it stands for its app's group, is always among the shown
    /// cards, and gets a fresh lifetime. Returns false if the card is not in the model (expired/muted/unknown).
    bool pinCard(quint32 notifyId, QString *pinnedKey = nullptr);
    QString pinnedKey() const { return m_pinnedKey; }
    /// Every toast held (shown or waiting), oldest first.
    QStringList keys() const;
    int hiddenCount() const;
    int suppressedCount() const { return m_suppressed; }

    /// How long ago a toast was posted ("now", "2 min"), by the model's clock; `postedAt` in seconds (0: unknown).
    Q_INVOKABLE QString age(qint64 postedAt) const;
    Q_INVOKABLE void invoke(const QString &key, const QString &actionKey);
    /// A click on the toast: its default action when it has one.
    Q_INVOKABLE void activate(const QString &key);
    /// The reply the person has typed into a toast's field (empty when there is none). The draft lives here, keyed
    /// by the toast, so a new toast of the same app cannot wipe it and the grouping can keep this toast on screen.
    Q_INVOKABLE QString draft(const QString &key) const;
    Q_INVOKABLE void setDraft(const QString &key, const QString &text);
    /// Whether the reply field of this toast is open (even while nothing is typed in it). The model keeps this, not
    /// only the text, so an open field survives a new toast of the same app and the grouping keeps the card on screen.
    Q_INVOKABLE bool replyOpen(const QString &key) const;
    Q_INVOKABLE void setReplyOpen(const QString &key, bool on);
    /// Whether any held toast has its reply field open (the surface keeps the keyboard while one is).
    Q_INVOKABLE bool anyReplyOpen() const;
    Q_INVOKABLE void reply(const QString &key, const QString &text);
    Q_INVOKABLE void dismiss(const QString &key);
    /// Pointer over it or keyboard focus in it: its time stops.
    Q_INVOKABLE void setHovered(const QString &key, bool on);
    /// Expire what is due at `now` (the timer calls it with the clock).
    void tick(qint64 now);

Q_SIGNALS:
    void actionRequested(const QString &key, const QString &actionKey);
    void replyRequested(const QString &key, const QString &text);
    /// reason: 1 expired, 2 dismissed by the person
    void dismissRequested(const QString &key, int reason);
    void appSeen(const QString &appKey, const QString &name);
    void countChanged();
    void suppressedChanged();
    void pinnedCardClosed(const QString &key);

private:
    struct Held
    {
        Toast t;
        qint64 seq = 0;       ///< arrival order (a replace keeps it)
        qint64 deadline = 0;  ///< 0: not counting (waiting, hovered, or until handled)
        qint64 remaining = -1;
        bool hovered = false;
        bool armed = false;   ///< its time was set when it first came on screen
        bool openReply = false; ///< its reply field is open (even with nothing typed in it)
        QString draft;        ///< reply text the person typed (kept while the toast is held)
        bool busy = false;    ///< answered, waiting for notifyd (a controller answer can take seconds): no second answer
    };
    /// Marks a toast that awaits its answer as answered (busy, clock stopped); false when it already was or is gone.
    /// An app's toast is never marked (true): notifyd closes it, or a resident one stays answerable.
    bool markBusy(const QString &key);
    void rebuild();
    void take(const QString &key);
    void arm(Held &h, qint64 now);
    void schedule();
    qint64 now() const { return m_clock(); }
    int indexOf(const QString &key) const;

    ToastSettings *m_settings;
    std::function<qint64()> m_clock;
    QList<Held> m_held;          ///< oldest first
    QStringList m_rows;          ///< keys of the rows shown, top first
    QString m_pinnedKey;
    QHash<QString, int> m_stack; ///< row key -> toasts of that app
    int m_hidden = 0, m_suppressed = 0;
    qint64 m_seq = 0;
    QTimer m_timer;
};
