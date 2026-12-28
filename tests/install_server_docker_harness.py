"""Shared bash-harness pieces for the install-server.sh Docker fallback tests.

The two test modules (test_install_server_docker_fallback.py for the
official-repo compose path, test_install_server_docker_rollback.py for the
rollback guarantees) both extract real functions from install-server.sh and
run them against stubbed sudo/dpkg/apt-get/curl/gpg on a fake apt root. These
constants and helpers are the common surface.
"""
from pathlib import Path

INSTALL_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "install-server.sh"

PREEXISTING_KEY = "PRE-EXISTING-CORPORATE-DOCKER-KEY\n"
PREEXISTING_LIST = "deb [signed-by=/etc/apt/keyrings/docker.asc] https://mirror.internal/docker bookworm stable\n"

# The fingerprint the script pins for download.docker.com's signing key; the
# gpg stub below must echo it or the function bails before touching apt.
DOCKER_FP = "9DC858229FC7DD38854AE2D88D81803C0EBFCD88"


def _extract_func(name: str) -> str:
    """Return the shell source text for a single function from install-server.sh.

    Extracts from `name() {` up to and including the closing `}` on its own
    line (standard bash function layout used throughout install-server.sh).
    """
    lines = INSTALL_SCRIPT.read_text().splitlines()
    collecting = False
    brace_depth = 0
    collected: list[str] = []
    for line in lines:
        if not collecting:
            if line.startswith(f"{name}()"):
                collecting = True
        if collecting:
            collected.append(line)
            brace_depth += line.count("{") - line.count("}")
            if brace_depth <= 0 and len(collected) > 1:
                break
    return "\n".join(collected)


# Stubs standing in for everything the fallback shells out to. `sudo` just
# drops a leading VAR=value env prefix and exec's the rest unprivileged; the
# /etc/apt prefix is redirected onto a temp root by _APT_ROOT_SUB below, so
# the test exercises the real control flow without touching the host.
_PREAMBLE = r"""
set -euo pipefail
log()  { printf '[log] %s\n' "$*" >&2; }
warn() { printf '[warn] %s\n' "$*" >&2; }

sudo() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            [A-Z_]*=*) shift; continue ;;
        esac
        break
    done
    "$@"
}

lsb_release() { echo "trixie"; }

# `dpkg -l` output the fallback greps for ^ii to decide what to remove.
# With DOCKER_BUILDX=1 the host also carries Debian's docker-buildx -- on
# trixie `docker.io` -> `docker-cli` -> `Recommends: docker-buildx`, and
# Debian's docker-buildx owns /usr/libexec/docker/cli-plugins/docker-buildx,
# the SAME path Docker's docker-buildx-plugin installs (VM run 4, lead msg
# 10096 item 2: dpkg "trying to overwrite ... which is also in package
# docker-buildx", rollback, "Docker Compose v2 is unavailable").
dpkg() {
    [[ "$DISTRO_PKGS" == "1" ]] || return 0
    printf 'ii  docker.io   20.10.25  amd64  Linux container runtime\n'
    printf 'ii  containerd  1.6.20    amd64  daemon to control runC\n'
    printf 'ii  runc        1.1.5     amd64  Open Container runtime\n'
    if [[ "${DOCKER_BUILDX:-0}" == "1" ]]; then
        printf 'ii  docker-buildx  0.13.1+ds1-2  amd64  Docker CLI plugin for extended build capabilities\n'
    fi
}

curl() {
    local out=""
    while [[ $# -gt 0 ]]; do
        [[ "$1" == "-o" ]] && { out="$2"; shift 2; continue; }
        shift
    done
    printf 'DOCKER-COM-OFFICIAL-KEY\n' > "$out"
}

gpg() { printf 'fpr:::::::::%s:\n' "$DOCKER_FP"; }

# Every apt-get invocation is journalled so the tests can assert that the
# distro packages were removed and then put back. Only the docker-ce install
# is failable -- a reinstall of docker.io must be able to succeed while the
# docker-ce transaction that triggered the rollback fails.
apt-get() {
    printf '%s\n' "$*" >> "$APT_LOG"
    for a in "$@"; do
        case "$a" in
            update)    return "$APT_UPDATE_RC" ;;
            remove)    return 0 ;;
            docker-ce) return "$APT_INSTALL_RC" ;;
        esac
    done
    return 0
}
"""
