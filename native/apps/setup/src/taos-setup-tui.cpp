// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-setup --tui: the text fallback of the first-run setup wizard (first-run
// setup slice 1). For machines with no display (servers, workers). It walks the
// same steps as the Qt app over the same /api/setup/first-run/... routes
// (tinyagentos/routes/first_run.py), so an agent and a headless machine drive
// setup through one API.
//
//   taos-setup --tui [--url http://host:port]
//
// The wizard is line-oriented: each step prints a prompt and reads a line from
// stdin. The password is read without echo where the terminal supports it. The
// controller URL defaults to the local controller.
#include <QCoreApplication>
#include <QEventLoop>
#include <QJsonArray>
#include <QJsonObject>
#include <QTextStream>
#include <QTimer>
#include <QUrl>

#include <cstdio>
#include <iostream>
#include <string>
#include <unistd.h>

#include "taosqt/client.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;
using namespace Taos;

namespace {

// One synchronous request against the controller. The Client lives on this
// thread, so a blocking wait on its event loop is safe here (the TUI has no
// other event loop). Bounded by a hard timeout so a dead controller cannot hang.
Result request(Client &client, const QString &method, const QString &path, const QJsonObject &body)
{
    Reply *reply = client.http(method, path, {}, QJsonValue(body));
    QEventLoop loop;
    QObject::connect(reply, &Reply::finished, &loop, &QEventLoop::quit);
    QTimer::singleShot(30000, &loop, &QEventLoop::quit);
    loop.exec();
    if (!reply->isFinished()) {
        reply->abort();
        return Result{QJsonValue::Null, Error{Error::Cancelled, QStringLiteral("the request was cancelled")}};
    }
    return reply->result();
}

QString readSecret(const QString &prompt)
{
    std::string line = getpass(prompt.toUtf8().constData());
    return QString::fromUtf8(line.c_str());
}

QString readStdin()
{
    std::string line;
    std::getline(std::cin, line);
    return QString::fromUtf8(line.c_str());
}

} // namespace

int tuiMain(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    const QStringList args = app.arguments().mid(1);

    QString baseUrl = QStringLiteral("http://127.0.0.1:6969");
    for (const QString &a : args) {
        if (a.startsWith(u"--url"_s))
            baseUrl = a.mid(6); // strip the "--url=" prefix
    }

    ClientOptions options;
    options.baseUrl = QUrl(baseUrl);
    Client client(options);

    QTextStream t(stdout);
    t << "taOS setup (text mode)" << Qt::endl;
    t << "Controller: " << baseUrl << Qt::endl << Qt::endl;

    // Step 1: what is this machine?
    t << "1) This is a new machine (become the controller)" << Qt::endl;
    t << "2) Join another machine" << Qt::endl;
    t << "Choose [1/2]: " << Qt::endl;
    const QString choice = readStdin();
    const QString mode = choice.trimmed() == u"2"_s ? u"join"_s : u"controller"_s;

    Result r = request(client, u"POST"_s, u"/api/setup/first-run/mode"_s,
                       QJsonObject{{u"mode"_s, mode}});
    if (!r.ok()) {
        t << "Could not set the mode: " << r.error.userMessage() << Qt::endl;
        return 1;
    }

    // The machine name: for a join it is the worker identity the controller
    // sees (item 4); for a controller it names the install. Asked once here so
    // both paths share it.
    t << Qt::endl << "Machine name: " << Qt::endl;
    const QString machineName = readStdin();

    if (mode == u"join"_s) {
        // Step 2b: find or enter a controller, then the pairing round-trip
        // (item 4, lead msg 10077, manual PIN): this machine shows the pairing
        // code, the controller owner enters it in taOS > Cluster > Add worker,
        // and this machine polls until the owner approves (the controller then
        // has this machine registered as a worker).
        t << Qt::endl << "Looking for controllers on this network..." << Qt::endl;
        Result d = request(client, u"GET"_s, u"/api/setup/first-run/discover"_s, QJsonObject());
        QJsonArray found = d.ok() ? d.value.toObject().value(u"controllers"_s).toArray() : QJsonArray();
        if (found.isEmpty()) {
            t << "No controllers found." << Qt::endl;
        } else {
            t << "Found:" << Qt::endl;
            for (const QJsonValue &v : found) {
                const QJsonObject o = v.toObject();
                t << "  - " << o.value(u"name"_s).toString() << u" at "
                  << o.value(u"host"_s).toString() << u":"
                  << o.value(u"port"_s).toInt() << Qt::endl;
            }
        }
        t << "Controller address (host or http://host:port): " << Qt::endl;
        const QString address = readStdin();
        Result j = request(client, u"POST"_s, u"/api/setup/first-run/join"_s,
                           QJsonObject{{u"url"_s, address}, {u"machine_name"_s, machineName}});
        if (!j.ok()) {
            t << "Could not join: " << j.error.userMessage() << Qt::endl;
            return 1;
        }
        const QJsonObject jv = j.value.toObject();
        t << Qt::endl << "==========================================================" << Qt::endl;
        t << "  Pairing code: " << jv.value(u"pairing_code"_s).toString() << Qt::endl;
        t << "  On the controller, open taOS > Cluster > Add worker" << Qt::endl;
        t << "  and enter this code. This machine joins automatically." << Qt::endl;
        t << "==========================================================" << Qt::endl;
        t << "Waiting for approval..." << Qt::endl;
        // Poll the pairing status until the owner approves (bounded: ~5 min).
        bool paired = false;
        for (int i = 0; i < 100; ++i) {
            QEventLoop wait;
            QTimer::singleShot(3000, &wait, &QEventLoop::quit);
            wait.exec();
            Result s = request(client, u"GET"_s, u"/api/setup/first-run/join/status"_s, QJsonObject());
            if (!s.ok()) {
                t << "Could not check the pairing: " << s.error.userMessage() << Qt::endl;
                return 1;
            }
            const QString status = s.value.toObject().value(u"status"_s).toString();
            if (status == u"paired"_s) { paired = true; break; }
        }
        if (!paired) {
            t << "Still waiting for approval. Run `taos-setup` again to resume:" << Qt::endl;
            t << "the pairing stays pending on this machine." << Qt::endl;
            return 1;
        }
        t << "Approved. This machine is registered." << Qt::endl;
        t << Qt::endl << "This machine is set up." << Qt::endl;
        return 0;
    }

    // Step 2a / 3: the owner account (controller mode). The machine name was
    // asked once above (shared with the join path).
    Result c;
    if (mode == u"controller"_s) {
        t << "Username: " << Qt::endl;
        const QString username = readStdin();
        const QString password = readSecret(u"Password (at least 8 characters): "_s);
        c = request(client, u"POST"_s, u"/api/setup/first-run/complete"_s,
                    QJsonObject{{u"username"_s, username},
                                {u"password"_s, password},
                                {u"machine_name"_s, machineName}});
    } else {
        c = request(client, u"POST"_s, u"/api/setup/first-run/complete"_s,
                    QJsonObject{{u"machine_name"_s, machineName}});
    }
    if (!c.ok()) {
        t << "Could not finish: " << c.error.userMessage() << Qt::endl;
        return 1;
    }

    t << Qt::endl << "This machine is set up." << Qt::endl;
    return 0;
}