// SPDX-License-Identifier: AGPL-3.0-or-later
// A secret typed into a form is hidden, is not logged, and is out of the form once it is saved or closed.
// Checks that involve it use QVERIFY with fixed words, so a failure never prints it.
#include <QLoggingCategory>
#include <QTemporaryFile>
#include <unistd.h>

#include "channelsdriver.h"

namespace {
const QString TOKEN = u"tok-NOT-A-TOKEN-5e1b77"_s;
const QString FIELD = u"token_bot_token_secret"_s;

/// Everything the process writes to stdout and stderr meanwhile, the client library's own output included.
class Written
{
public:
    Written()
    {
        m_file.open();
        fflush(nullptr);
        for (int i = 0; i < 2; ++i) {
            m_old[i] = dup(i + 1);
            dup2(m_file.handle(), i + 1);
        }
    }
    ~Written() { stop(); }
    QString stop()
    {
        if (m_old[0] >= 0) {
            fflush(nullptr);
            for (int i = 0; i < 2; ++i) {
                dup2(m_old[i], i + 1);
                close(m_old[i]);
                m_old[i] = -1;
            }
        }
        QFile f(m_file.fileName());
        return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
    }

private:
    QTemporaryFile m_file;
    int m_old[2] = {-1, -1};
};
} // namespace

class TstChannelsSecrets : public QObject
{
    Q_OBJECT
    std::unique_ptr<ChannelsDriver> d;

    /// The add form for Telegram with the token typed.
    bool typed(int w = 1240, int h = 800)
    {
        return d->openList(w, h) && d->click(u"sideAction"_s) && d->click(u"kind_telegram"_s)
               && d->choose(u"agent"_s, u"pip"_s) && d->type(FIELD, TOKEN);
    }
    bool hidden(const QString &name) { return d->visible(name)->property("echoMode").toInt() == 2; } // TextInput.Password
    /// No item of the window holds it, shown or not.
    bool nowhere() const
    {
        return waitFor([&] {
            return !findItem(d->win->contentItem(), [](QQuickItem *i) {
                return i->property("text").toString().contains(TOKEN) || i->property("token").toString().contains(TOKEN)
                       || i->property("value").toString().contains(TOKEN);
            });
        }, 3000);
    }

private Q_SLOTS:
    void initTestCase()
    {
        d = std::make_unique<ChannelsDriver>();
        QVERIFY(d->fake.ok());
    }
    void cleanupTestCase() { d.reset(); }

    void a_secret_is_hidden_while_it_is_typed()
    {
        QVERIFY2(typed(), qPrintable(d->why));
        QVERIFY(hidden(FIELD));
        QVERIFY2(!d->spoken().contains(TOKEN), "the token can be read off the window");
    }

    void a_webhook_address_can_hold_a_key_and_is_hidden_too()
    {
        QVERIFY2(d->openList() && d->click(u"sideAction"_s) && d->click(u"kind_webhook"_s), qPrintable(d->why));
        QVERIFY2(d->type(u"field_url"_s, TOKEN), qPrintable(d->why));
        QVERIFY(hidden(u"field_url"_s));
        QVERIFY2(!d->spoken().contains(TOKEN), "the address can be read off the window");
        // a server's address is not a secret: a person has to see what they type
        QVERIFY2(d->click(u"sheetBack"_s) && d->click(u"kind_matrix"_s) && d->shown(u"field_homeserver"_s),
                 qPrintable(d->why));
        QVERIFY(!hidden(u"field_homeserver"_s));
    }

    void closing_the_form_clears_it_data()
    {
        QTest::addColumn<QString>("by");
        for (const char *by : {"formCancel", "sheetClose", "sheetBack", "escape", "signOut"})
            QTest::newRow(by) << QString::fromLatin1(by);
    }
    void closing_the_form_clears_it()
    {
        QFETCH(QString, by);
        QVERIFY2(typed(), qPrintable(d->why));
        if (by == u"escape"_s)
            QTest::keyClick(d->win, Qt::Key_Escape);
        else if (by == u"signOut"_s)
            d->host->session().signOut();
        else
            QVERIFY2(d->click(by), qPrintable(d->why));
        QVERIFY2(d->gone(FIELD), qPrintable(d->why));
        QVERIFY2(nowhere(), "the token is still in the window");
        if (by == u"signOut"_s) {
            QVERIFY2(d->gone(u"sheetBox"_s), qPrintable(d->why));
            return;
        }
        if (by != u"sheetBack"_s)
            QVERIFY2(d->click(u"sideAction"_s), qPrintable(d->why));
        QVERIFY2(d->click(u"kind_telegram"_s) && d->shown(FIELD), qPrintable(d->why));
        QVERIFY(d->textOf(FIELD).isEmpty());
    }

    void closing_the_edit_form_clears_it()
    {
        QVERIFY2(d->openList() && d->click(u"channel_1"_s) && d->click(u"edit"_s)
                     && d->choose(u"choice_bot_token_secret"_s, u"new"_s) && d->type(FIELD, TOKEN),
                 qPrintable(d->why));
        QVERIFY2(d->click(u"formCancel"_s) && d->gone(FIELD), qPrintable(d->why));
        QVERIFY2(nowhere(), "the token is still in the window");
        QVERIFY2(d->click(u"edit"_s) && d->choose(u"choice_bot_token_secret"_s, u"new"_s) && d->shown(FIELD),
                 qPrintable(d->why));
        QVERIFY(d->textOf(FIELD).isEmpty());
    }

    void saving_writes_no_log_line_with_it_and_clears_it()
    {
        QLoggingCategory::setFilterRules(u"taos*.debug=true"_s);
        qputenv("RUST_LOG", "trace");
        Written out;
        const bool done = typed() && d->click(u"formSubmit"_s) && d->gone(FIELD);
        fprintf(stderr, "END-MARK\n");
        const QString written = out.stop();
        QVERIFY2(done, qPrintable(d->why));
        QVERIFY(written.contains(u"END-MARK"_s)); // the capture did work
        QVERIFY2(!written.contains(TOKEN), "the token was written to the log");
        QVERIFY2(nowhere(), "the token is still in the window");
        QVERIFY(!d->stored(u"pip"_s, u"telegram"_s).isEmpty());
    }

    // The token is stored by then: leaving the form open would keep it there and save it a second time.
    void a_save_that_cannot_be_switched_off_again_still_clears_it()
    {
        QVERIFY2(d->openList(1240, 800, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/channels/5/toggle"_s},
                                                                 {u"status"_s, 500}, {u"times"_s, 9}}}}),
                 qPrintable(d->why));
        QVERIFY2(d->click(u"channel_2"_s) && d->click(u"edit"_s) && d->choose(u"choice_email_secret"_s, u"new"_s)
                     && d->type(u"token_email_secret"_s, TOKEN) && d->click(u"formSubmit"_s)
                     && d->gone(u"token_email_secret"_s),
                 qPrintable(d->why));
        QVERIFY2(nowhere(), "the token is still in the window");
        QVERIFY2(d->shown(u"actionError"_s), qPrintable(d->why));
        QVERIFY(d->spoken().contains(u"it may be switched on now"_s));
    }
};

QTEST_MAIN(TstChannelsSecrets)
#include "tst_channels_secrets.moc"
