// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCommandLineParser>
#include <QCoreApplication>
#include <QDBusConnection>
#include <QSocketNotifier>
#include <csignal>
#include <cstdio>
#include <unistd.h>

#include "lockwatch.h"
#include "mprissource.h"
#include "pilltimer.h"
#include "pillservice.h"
#include "pillstore.h"
#include "toastsettings.h"

namespace {
int g_sigPipe[2] = {-1, -1};
void onSignal(int) {
    const char c = 1;
    const ssize_t r = write(g_sigPipe[1], &c, 1);
    (void)r;
}
}  // namespace

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("taos-pilld"));
    app.setApplicationVersion(QStringLiteral(TAOS_PILLD_VERSION));

    QCommandLineParser p;
    p.setApplicationDescription(QStringLiteral("taOS pill state daemon"));
    p.addHelpOption();
    p.addVersionOption();
    p.process(app);

    if (pipe(g_sigPipe) != 0) return 1;
    struct sigaction sa {};
    sa.sa_handler = onSignal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, nullptr);
    sigaction(SIGINT, &sa, nullptr);
    QSocketNotifier sigNotifier(g_sigPipe[0], QSocketNotifier::Read);
    QObject::connect(&sigNotifier, &QSocketNotifier::activated, &app, [&] {
        char c;
        const ssize_t r = read(g_sigPipe[0], &c, 1);
        (void)r;
        QCoreApplication::quit();
    });

    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected()) {
        fprintf(stderr, "taos-pilld: cannot connect to session D-Bus\n");
        return 1;
    }

    Taos::Pilld::PillStore store;
    ToastSettings toastSettings;
    store.setToastSettings(&toastSettings);
    Taos::Pairing::LockWatch lockWatch(bus);
    store.setLocked(lockWatch.locked());
    QObject::connect(&lockWatch, &Taos::Pairing::LockWatch::lockedChanged,
                     &store, &Taos::Pilld::PillStore::setLocked);
    lockWatch.start();

    Taos::Pilld::PillService service(&store);
    if (!service.attach(bus)) {
        fprintf(stderr, "taos-pilld: failed to register %s on session bus\n", Taos::Pilld::kServiceName);
        return 1;
    }
    Taos::Pilld::MprisSource mpris(&store);
    Taos::Pilld::PillTimer timer(&store, Taos::Pilld::PillTimer::defaultPath());
    service.setSources(&mpris, &timer);
    mpris.start(bus);
    timer.start(bus);
    fprintf(stderr, "taos-pilld %s ready on %s\n", TAOS_PILLD_VERSION, Taos::Pilld::kServiceName);
    return app.exec();
}
