// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-piece-host PROGRAM [ARG...]: run a desktop piece that is a script, and be the process its supervisor holds.
//
// The desktop updaters already installed count a piece as running only while its executable lies under /opt/taos.
// A script's executable is the system's Python or sh. This program lies under /opt/taos and stands in for the script:
//   - TERM, HUP, INT, QUIT, USR1 and USR2 sent to it go to the script;
//   - it ends when the script ends, with the same status (or by the same signal);
//   - when it dies in any way, KILL included, the kernel sends the script TERM.
// Plain C and Linux calls only: no Qt, no C++ runtime, and it builds with musl.
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

static const int passed_on[] = {SIGTERM, SIGHUP, SIGINT, SIGQUIT, SIGUSR1, SIGUSR2};

static int end_like(int status)
{
    if (WIFEXITED(status))
        return WEXITSTATUS(status);
    const int sig = WTERMSIG(status);
    const struct rlimit no_core = {0, 0};   // the script left its own core file, if any: none of ours on top
    setrlimit(RLIMIT_CORE, &no_core);
    signal(sig, SIG_DFL);
    sigset_t only;
    sigemptyset(&only);
    sigaddset(&only, sig);
    raise(sig);
    sigprocmask(SIG_UNBLOCK, &only, NULL);
    return 128 + sig;
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: taos-piece-host PROGRAM [ARG...]\n");
        return 2;
    }
    signal(SIGCHLD, SIG_DFL);   // an inherited "ignore" would take the script's status away
    sigset_t waited, before;
    sigemptyset(&waited);
    sigaddset(&waited, SIGCHLD);
    for (size_t i = 0; i < sizeof passed_on / sizeof *passed_on; i++)
        sigaddset(&waited, passed_on[i]);
    sigprocmask(SIG_BLOCK, &waited, &before);   // before the fork, so that no signal is lost in between

    const pid_t host = getpid();
    const pid_t child = fork();
    if (child < 0) {
        fprintf(stderr, "taos-piece-host: cannot start a process: %s\n", strerror(errno));
        return 1;
    }
    if (child == 0) {
        prctl(PR_SET_PDEATHSIG, SIGTERM);
        if (getppid() != host)      // it died before the line above
            _exit(1);
        sigprocmask(SIG_SETMASK, &before, NULL);
        execv(argv[1], argv + 1);
        const int why = errno;
        fprintf(stderr, "taos-piece-host: cannot run %s: %s\n", argv[1], strerror(why));
        _exit(why == ENOENT ? 127 : 126);
    }
    for (;;) {
        const int sig = sigwaitinfo(&waited, NULL);
        if (sig < 0)
            continue;               // interrupted, for example by a stop and continue
        if (sig != SIGCHLD) {
            kill(child, sig);       // not reaped yet, so the number is still the script's
            continue;
        }
        int status;
        if (waitpid(child, &status, WNOHANG) == child)
            return end_like(status);
    }
}
