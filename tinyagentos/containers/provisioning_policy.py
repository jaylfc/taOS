from __future__ import annotations

"""Provisioning policy: decides what happens to a container request.

The policy is driven entirely by config (``app.state.config.container_provisioning``):

- ``quota``: max containers an agent may have auto-approved at once.
- ``threshold``: if an agent already has >= threshold non-terminal requests,
  the new request is escalated to a Decisions-app item for Jay instead of
  auto-approving or pending.
- ``per_agent_quota`` / ``per_agent_threshold``: per-agent overrides.

A request is auto-approved when the agent's current non-terminal count is
below the effective quota. When the count sits between the quota and the
threshold, the request lands in ``pending-approval`` (manual review). When
the count meets or exceeds the threshold, the request is escalated to a
Decision and its state is set to ``pending-approval`` so a human can resolve
the Decision and then approve/reject.

The policy engine is intentionally pure: it takes a count and returns a
verdict. The route wires the verdict to the store + DecisionStore.
"""

from dataclasses import dataclass

# Policy verdicts
APPROVE = "approve"
PENDING = "pending-approval"
ESCALATE = "escalate"

_VERDICT_PRIORITY = {APPROVE: 0, PENDING: 1, ESCALATE: 2}


@dataclass
class PolicyConfig:
    quota: int
    threshold: int
    per_agent_quota: dict = None
    per_agent_threshold: dict = None

    def __post_init__(self):
        self.per_agent_quota = self.per_agent_quota or {}
        self.per_agent_threshold = self.per_agent_threshold or {}

    @classmethod
    def from_app_config(cls, config) -> "PolicyConfig":
        import logging

        log = logging.getLogger(__name__)
        cp = getattr(config, "container_provisioning", None)
        if cp is None or not isinstance(cp, dict):
            cp = {}

        def _bounded(name: str, default: int) -> int:
            value = cp.get(name, default)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                log.warning(
                    "container_provisioning.%s is invalid (%r); using default %d",
                    name, value, default,
                )
                return default
            return value

        def _per_agent(name: str, default: dict) -> dict:
            raw = cp.get(name, default)
            if raw is None:
                log.warning(
                    "container_provisioning.%s is invalid (null); skipping it",
                    name,
                )
                return dict(default)
            if not isinstance(raw, dict):
                log.warning(
                    "container_provisioning.%s is invalid (%r); skipping it",
                    name, raw,
                )
                return dict(default)
            good = {}
            for key, value in raw.items():
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    log.warning(
                        "container_provisioning.%s[%r] is invalid (%r); skipping it",
                        name, key, value,
                    )
                    continue
                good[key] = value
            return good

        return cls(
            quota=_bounded("quota", 2),
            threshold=_bounded("threshold", 5),
            per_agent_quota=_per_agent("per_agent_quota", {}),
            per_agent_threshold=_per_agent("per_agent_threshold", {}),
        )


class ProvisioningPolicy:
    """Evaluates container requests against quota + threshold rules."""

    def __init__(self, config: PolicyConfig | None = None):
        self._config = config

    def configure(self, config: PolicyConfig) -> None:
        self._config = config

    @property
    def config(self) -> PolicyConfig | None:
        return self._config

    def _effective_limits(self, canonical_id: str) -> tuple[int, int]:
        if self._config is None:
            return 2, 5
        quota = self._config.per_agent_quota.get(canonical_id, self._config.quota)
        threshold = self._config.per_agent_threshold.get(canonical_id, self._config.threshold)
        if threshold < quota:
            threshold = quota
        return quota, threshold

    def evaluate(self, canonical_id: str, active_count: int) -> str:
        """Return the policy verdict for an agent's request given its current
        non-terminal container count."""
        quota, threshold = self._effective_limits(canonical_id)
        if active_count >= threshold:
            return ESCALATE
        if active_count >= quota:
            return PENDING
        return APPROVE


# --- runtime capability error (jaylfc/taOS#122) -----------------------------
#
# The installer gained a ``--runtime lxc|docker`` flag (LXC stays the default).
# When the operator pins a runtime that the host cannot actually provide, the
# request must fail with a clear capability error rather than silently falling
# back to a different runtime. This pure helper builds that error; the caller
# decides how to surface it (installer die() / backend warning).

#: The runtimes the installer ``--runtime`` flag accepts. ``lxc`` is the
#: default (verbatim from Jay's 2026-12-09 decision); ``docker`` is the opt-in.
INSTALLER_RUNTIME_CHOICES = ("lxc", "docker")

#: The runtime each installer choice maps to for the availability probe.
INSTALLER_RUNTIME_PROBES = {"lxc": "incus", "docker": "docker"}


class RuntimeUnavailableError(Exception):
    """The requested container runtime is not available on this host.

    Carries ``runtime`` (the name that was requested) and ``probed`` (the CLI
    the availability probe looked for) so callers can build a precise message.
    """

    def __init__(self, runtime: str, probed: str):
        self.runtime = runtime
        self.probed = probed
        super().__init__(
            f"container runtime '{runtime}' is unavailable on this host: the "
            f"'{probed}' command was not found on PATH. Install it "
            f"(e.g. 'sudo apt install incus' for lxc, or 'sudo apt install "
            f"docker.io' for docker) or pick another runtime with "
            f"--runtime (lxc|docker)."
        )


def check_runtime_available(runtime: str, available: set | None = None) -> None:
    """Raise :class:`RuntimeUnavailableError` when ``runtime`` cannot run here.

    ``available`` is the set of runtime names the host provides (from
    ``detect_runtime``'s vocabulary: ``lxc`` / ``docker`` / ``podman`` /
    ``apple`` / ``native`` / ``none``). When omitted, the probe resolves the
    runtime's CLI from ``INSTALLER_RUNTIME_PROBES`` via ``shutil.which``.
    """
    import shutil

    if available is None:
        probed = INSTALLER_RUNTIME_PROBES.get(runtime, runtime)
        if shutil.which(probed) is None:
            raise RuntimeUnavailableError(runtime, probed)
        return
    if runtime not in available:
        probed = INSTALLER_RUNTIME_PROBES.get(runtime, runtime)
        raise RuntimeUnavailableError(runtime, probed)
