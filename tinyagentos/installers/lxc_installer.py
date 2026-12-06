from __future__ import annotations

import logging
import re
import secrets
import shlex
import time
from pathlib import Path

import tinyagentos.containers as containers
from tinyagentos.config import AppConfig
from tinyagentos.installers.base import AppInstaller
from tinyagentos.installers.port_allocator import allocate_host_port

logger = logging.getLogger(__name__)

# Gitea version pinned here; manifest may override via install_config["gitea_version"].
_DEFAULT_GITEA_VERSION = "1.22.6"

_SYSTEMD_UNIT = """\
[Unit]
Description=Gitea (Git with a cup of tea)
After=network.target

[Service]
RestartSec=2s
Type=simple
User=git
WorkingDirectory=/home/git
ExecStart=/usr/local/bin/gitea web -c /etc/gitea/app.ini
Restart=always
Environment=USER=git HOME=/home/git GITEA_WORK_DIR=/home/git

[Install]
WantedBy=multi-user.target
"""

_APP_INI_TEMPLATE = """\
[server]
HTTP_PORT = 3000
ROOT_URL = {root_url}
SSH_PORT = 2222

[database]
DB_TYPE = sqlite3
PATH = /home/git/gitea.db

[security]
INSTALL_LOCK = true
SECRET_KEY = {secret_key}
INTERNAL_TOKEN = {internal_token}

[service]
DISABLE_REGISTRATION = true
"""


def _render_app_ini(app_id: str = "gitea-lxc") -> str:
    """Render app.ini with proxy-aware ROOT_URL.

    Gitea uses ROOT_URL to build absolute URLs for avatars, clone URLs, and
    redirect targets. Hardcoding http://localhost:3000/ breaks any request
    routed through the controller proxy at /apps/{app_id}/ — the browser
    would be sent back to localhost:3000 which isn't reachable.

    Setting ROOT_URL to /apps/{app_id}/ makes Gitea emit relative-to-root
    URLs that the controller proxy will correctly re-route to the container.
    """
    return _APP_INI_TEMPLATE.format(
        secret_key=secrets.token_hex(32),
        internal_token=secrets.token_hex(32),
        root_url=f"/apps/{app_id}/",
    )


def _build_gpu_devices(pci_addresses: list[str]) -> list[dict]:
    """Build incus GPU device configs from PCI addresses.

    Each device gets:
    - type: gpu
    - gputype: physical
    - pci: <address>
    - nvidia.runtime: true

    The order of devices in the returned list matches the order of PCI addresses,
    which ensures the in-container CUDA device order follows the declared order.
    """
    devices = []
    for idx, pci in enumerate(pci_addresses):
        devices.append({
            "type": "gpu",
            "gputype": "physical",
            "pci": pci,
            "nvidia.runtime": True,
        })
    return devices


async def _check_nvidia_toolkit() -> tuple[bool, str]:
    """Check if nvidia-container-toolkit is available on the host.

    Returns (available, error_message).
    """
    code, output = await containers._run(["nvidia-ctk", "--version"])
    if code != 0:
        return False, "nvidia-container-toolkit (nvidia-ctk) not found or not executable"
    return True, ""


async def _check_nvidia_driver() -> tuple[bool, str]:
    """Check if NVIDIA driver is available on the host.

    Returns (available, error_message).
    """
    code, output = await containers._run(["nvidia-smi", "-L"])
    if code != 0:
        return False, "NVIDIA driver not found (nvidia-smi failed)"
    return True, ""


def _parse_memlock_limit(limit: str | None) -> str | None:
    """Parse memlock_limit value for incus limits.kernel.memlock.

    Accepts "unlimited" or a size string like "64GiB". Returns the value
    as incus expects it, or None if not set.
    """
    if limit is None:
        return None
    return limit


_PCI_ADDRESS_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]$")


def _validate_pci_address_format(addr: str) -> tuple[bool, str]:
    """Validate PCI address format (DDDD:BB:DD.F).

    Returns (valid, error_message).
    """
    if not _PCI_ADDRESS_RE.match(addr):
        return False, f"Invalid PCI address format: {addr!r} (expected DDDD:BB:DD.F)"
    return True, ""


async def _is_gpu_pci_address(addr: str) -> tuple[bool, str]:
    """Check if a PCI address corresponds to a GPU device (class 0x03xxxx).

    Reads /sys/bus/pci/devices/<addr>/class and verifies it starts with 0x03.

    Returns (is_gpu, error_message).
    """
    class_path = Path(f"/sys/bus/pci/devices/{addr.lower()}/class")
    try:
        class_hex = class_path.read_text().strip()
    except FileNotFoundError:
        return False, f"PCI device not found: {addr}"
    except OSError as e:
        return False, f"Failed to read PCI class for {addr}: {e}"

    # PCI class 0x03xxxx = Display controller (0x0300) / 3D controller (0x0302) / etc.
    try:
        class_val = int(class_hex, 16)
    except ValueError:
        return False, f"Invalid PCI class value: {class_hex}"

    if (class_val >> 16) != 0x03:
        return False, f"PCI device {addr} is not a GPU (class={class_hex}, expected 0x03xxxx)"
    return True, ""


class LXCInstaller(AppInstaller):
    """Install a service into an isolated incus/LXC container.

    Supports both Gitea-specific installs (legacy) and generic container
    installs driven by manifest configuration. Generic installs support:
    - GPU pass-through by PCI address with nvidia.runtime
    - Memory limits, memlock limits, swap control
    - Start hook that waits for declared host mounts
    """

    CONTAINER_PREFIX = "taos-svc-"

    def _container_name(self, app_id: str) -> str:
        return f"{self.CONTAINER_PREFIX}{app_id}"

    def _is_gitea_install(self, install_config: dict) -> bool:
        """Detect if this is a Gitea-specific install (legacy behavior)."""
        # Gitea installs declare gitea_version explicitly.
        return "gitea_version" in install_config

    async def install(
        self,
        app_id: str,
        install_config: dict,
        *,
        admin_password: str,
        taos_username: str = "admin",
        taos_email: str = "",
        restore_tarball: str | None = None,
        target_remote: str | None = None,
        gpu_pci_addresses: list[str] | None = None,
        lifecycle: dict | None = None,
        config: "AppConfig | None" = None,
    ) -> dict:
        """Install app_id into a new LXC container.

        Parameters
        ----------
        app_id:
            Catalog app identifier (used as container name suffix).
        install_config:
            ``install`` block from the manifest YAML. Supported keys:
            - image: base image (default: images:debian/bookworm)
            - memory_limit: memory limit string (default: 512MiB)
            - cpu_limit: CPU cores (default: 1)
            - gpu: dict with keys "kind" (must be "cuda") and "count" (int)
            - memlock_limit: memlock limit for incus (e.g. "unlimited")
            - swap: boolean, whether to enable memory swap (default: True)
            - wait_for_mounts: list of host mount paths to wait for before starting
            - service_name: systemd service name for generic installs
            - ports: list of container ports to publish via proxy
            - ui_port: container port for UI (used for proxy)
            - ui_path: UI path for proxy
            - state_paths: list of container paths to create for state
        admin_password:
            Password for the initial service admin account. Required for Gitea
            installs unless restore_tarball is set.
        taos_username:
            taOS username — becomes the Gitea admin username (Gitea installs only).
        taos_email:
            taOS user email — becomes the Gitea admin email (Gitea installs only).
        restore_tarball:
            Path on the HOST filesystem to a tar archive containing service
            state (e.g. /etc/gitea/, /home/git/). When set, DB migration and
            admin-user creation are skipped and app.ini is restored from the
            tarball instead of being freshly generated (Gitea installs only).
        target_remote:
            incus remote name. When set, all container operations target
            ``<target_remote>:<container_name>`` instead of the local daemon.
        gpu_pci_addresses:
            List of PCI addresses for GPU pass-through, provided at install time
            by the owner (Store install dialog / CLI flag). Must match the count
            declared in the manifest's gpu.count. Each address is validated
            against /sys/bus/pci/devices/<addr>/class (must be 0x03xxxx).
        lifecycle:
            ``lifecycle`` block from the manifest YAML. Used to determine if
            the service should be registered as an LLM backend (backend_type:
            "openai-compatible") and for health check configuration.
        config:
            Optional AppConfig instance. When provided and the service has
            lifecycle.backend_type == "openai-compatible", the backend is
            registered in config.backends with the real allocated URL.
        """
        is_gitea = self._is_gitea_install(install_config)

        if is_gitea and not restore_tarball and not admin_password:
            raise ValueError("admin_password is required for LXC installs")

        container_name = self._container_name(app_id)
        # Qualify container name with remote when targeting a remote host.
        incus_name = f"{target_remote}:{container_name}" if target_remote else container_name

        # Fail cleanly if container already exists.
        # For remote targets, container_exists uses `incus list` which doesn't
        # accept remote:name — fall back to `incus info` which does.
        if target_remote:
            _info_code, _ = await containers._run(["incus", "info", incus_name])
            _exists = _info_code == 0
        else:
            _exists = await containers.container_exists(incus_name)
        if _exists:
            raise RuntimeError(
                f"Container '{container_name}' already exists. "
                "Uninstall first or choose a different app_id."
            )

        image = install_config.get("image", "images:debian/bookworm")
        memory_limit = install_config.get("memory_limit", "512MiB")
        cpu_limit = int(install_config.get("cpu_limit", 1))

        # GPU configuration: manifest declares need via gpu:{kind:"cuda",count:N}
        # Owner grants PCI addresses at install time via gpu_pci_addresses kwarg.
        # Reject legacy gpu_pci_addresses in manifest unconditionally
        if "gpu_pci_addresses" in install_config:
            return {
                "success": False,
                "error": "Manifest must not contain 'gpu_pci_addresses'; declare GPU need via 'gpu: {kind: \"cuda\", count: N}' instead"
            }

        gpu_manifest = install_config.get("gpu")
        if gpu_manifest is not None:
            # Validate manifest gpu structure
            if not isinstance(gpu_manifest, dict):
                return {"success": False, "error": "Manifest 'gpu' must be an object with 'kind' and 'count'"}
            if gpu_manifest.get("kind") != "cuda":
                return {"success": False, "error": f"Unsupported GPU kind: {gpu_manifest.get('kind')!r}; only 'cuda' is supported"}
            gpu_count = gpu_manifest.get("count")
            if not isinstance(gpu_count, int) or gpu_count < 1:
                return {"success": False, "error": "Manifest 'gpu.count' must be a positive integer"}

            # gpu_pci_addresses must be provided at install time
            if gpu_pci_addresses is None:
                return {"success": False, "error": f"GPU install requires {gpu_count} PCI address(es) via gpu_pci_addresses parameter"}
            if len(gpu_pci_addresses) != gpu_count:
                return {
                    "success": False,
                    "error": f"GPU count mismatch: manifest declares {gpu_count} but {len(gpu_pci_addresses)} PCI address(es) granted"
                }

            # Validate each PCI address
            for addr in gpu_pci_addresses:
                valid, err = _validate_pci_address_format(addr)
                if not valid:
                    return {"success": False, "error": err}
                is_gpu, err = await _is_gpu_pci_address(addr)
                if not is_gpu:
                    return {"success": False, "error": err}
        else:
            # No GPU declared in manifest; ignore any granted addresses
            gpu_pci_addresses = []

        memlock_limit = install_config.get("memlock_limit")
        swap = install_config.get("swap")
        wait_for_mounts = install_config.get("wait_for_mounts", [])

        # Generic service configuration
        service_name = install_config.get("service_name")
        ports = install_config.get("ports", [])
        ui_port = install_config.get("ui_port")
        ui_path = install_config.get("ui_path", "/")
        state_paths = install_config.get("state_paths", [])

        # If GPU is requested, validate nvidia-container-toolkit and driver
        if gpu_pci_addresses:
            toolkit_ok, toolkit_err = await _check_nvidia_toolkit()
            if not toolkit_ok:
                return {"success": False, "error": f"GPU install refused: {toolkit_err}"}
            driver_ok, driver_err = await _check_nvidia_driver()
            if not driver_ok:
                return {"success": False, "error": f"GPU install refused: {driver_err}"}

        # Build GPU devices
        gpu_devices = _build_gpu_devices(gpu_pci_addresses) if gpu_pci_addresses else []

        # Step 1: Create container with devices.
        logger.info("LXCInstaller: creating container %s from %s", incus_name, image)
        result = await containers.create_container(
            incus_name,
            image=image,
            memory_limit=memory_limit,
            cpu_limit=cpu_limit,
            devices=gpu_devices,
        )
        if not result.get("success"):
            raise RuntimeError(f"Container creation failed: {result.get('error', '')}")

        try:
            # Apply additional incus config for memlock and swap (only if explicitly provided)
            if memlock_limit is not None:
                memlock_val = _parse_memlock_limit(memlock_limit)
                await containers._run([
                    "incus", "config", "set", incus_name, "limits.kernel.memlock", memlock_val
                ])
            if swap is not None:
                swap_val = "true" if swap else "false"
                await containers._run([
                    "incus", "config", "set", incus_name, "limits.memory.swap", swap_val
                ])

            # Step 2: Wait for network readiness.
            import asyncio
            for _ in range(15):
                code, output = await containers.exec_in_container(
                    incus_name, ["hostname", "-I"], timeout=10
                )
                if code == 0 and output.strip():
                    break
                await asyncio.sleep(2)
            else:
                raise RuntimeError("Container did not get a network address in time")

            if is_gitea:
                return await self._install_gitea(
                    incus_name, app_id, install_config, admin_password,
                    taos_username, taos_email, restore_tarball, target_remote,
                    ui_port, ui_path
                )
            else:
                return await self._install_generic_service(
                    incus_name, app_id, install_config,
                    service_name, ports, ui_port, ui_path, state_paths,
                    wait_for_mounts, target_remote, lifecycle, config,
                    gpu_pci_addresses=gpu_pci_addresses,
                )

        except Exception:
            logger.exception(
                "LXCInstaller: rolling back — destroying container %s", incus_name
            )
            await containers.destroy_container(incus_name)
            raise

    async def _install_gitea(
        self,
        incus_name: str,
        app_id: str,
        install_config: dict,
        admin_password: str,
        taos_username: str,
        taos_email: str,
        restore_tarball: str | None,
        target_remote: str | None,
        ui_port: int | None,
        ui_path: str,
    ) -> dict:
        """Install Gitea into the container (legacy behavior)."""
        gitea_version = install_config.get("gitea_version", _DEFAULT_GITEA_VERSION)

        # Step 3: Install base packages and create git system user.
        logger.info("LXCInstaller: installing packages in %s", incus_name)
        code, output = await containers.exec_in_container(
            incus_name,
            [
                "bash", "-c",
                "apt-get update -qq && "
                "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "
                "--no-install-recommends git sqlite3 wget ca-certificates && "
                "useradd --system --create-home --shell /bin/bash git",
            ],
            timeout=300,
        )
        if code != 0:
            raise RuntimeError(f"Package install failed: {output}")

        # Step 4: Download Gitea binary (auto-detect arch).
        logger.info("LXCInstaller: downloading Gitea %s", gitea_version)
        code, output = await containers.exec_in_container(
            incus_name,
            [
                "bash", "-c",
                f"ARCH=$(dpkg --print-architecture) && "
                f"wget -q -O /usr/local/bin/gitea "
                f"https://dl.gitea.com/gitea/{gitea_version}/gitea-{gitea_version}-linux-${{ARCH}} && "
                f"chmod +x /usr/local/bin/gitea",
            ],
            timeout=300,
        )
        if code != 0:
            raise RuntimeError(f"Gitea download failed: {output}")

        # Step 5: Write systemd unit.
        logger.info("LXCInstaller: writing systemd unit")
        code, output = await containers.exec_in_container(
            incus_name,
            ["bash", "-c", f"cat > /etc/systemd/system/gitea.service << 'TAOS_EOF'\n{_SYSTEMD_UNIT}\nTAOS_EOF"],
        )
        if code != 0:
            raise RuntimeError(f"Failed to write systemd unit: {output}")

        if restore_tarball:
            # Restore mode: push the tarball and extract over state paths.
            # app.ini, DB, and repos come from the tarball — skip writing app.ini
            # and skip DB migration + admin user creation.
            logger.info("LXCInstaller: restore mode — pushing tarball %s", restore_tarball)
            push_code, push_out = await containers.push_file(
                incus_name, restore_tarball, "/tmp/restore.tar"
            )
            if push_code != 0:
                raise RuntimeError(f"Failed to push restore tarball: {push_out}")

            logger.info("LXCInstaller: extracting tarball in container")
            code, output = await containers.exec_in_container(
                incus_name,
                ["tar", "--numeric-owner", "-xpf", "/tmp/restore.tar", "-C", "/"],
                timeout=300,
            )
            if code != 0:
                raise RuntimeError(f"Failed to extract restore tarball: {output}")

            # Clean up tarball inside container.
            await containers.exec_in_container(incus_name, ["rm", "-f", "/tmp/restore.tar"])
        else:
            # Fresh install: create /etc/gitea, write app.ini with new secrets.
            logger.info("LXCInstaller: writing config")
            code, output = await containers.exec_in_container(
                incus_name,
                ["bash", "-c", "mkdir -p /etc/gitea && chown root:git /etc/gitea && chmod 770 /etc/gitea"],
            )
            if code != 0:
                raise RuntimeError(f"Failed to create /etc/gitea: {output}")

            app_ini = _render_app_ini(app_id=app_id)
            code, output = await containers.exec_in_container(
                incus_name,
                ["bash", "-c",
                 f"cat > /etc/gitea/app.ini << 'TAOS_EOF'\n{app_ini}\nTAOS_EOF\n"
                 "chown root:git /etc/gitea/app.ini && chmod 660 /etc/gitea/app.ini"],
            )
            if code != 0:
                raise RuntimeError(f"Failed to write app.ini: {output}")

            # Step 6: First-boot DB migration + admin user creation.
            logger.info("LXCInstaller: running Gitea DB migration")
            code, output = await containers.exec_in_container(
                incus_name,
                ["su", "-", "git", "-c", "GITEA_WORK_DIR=/home/git gitea migrate -c /etc/gitea/app.ini"],
                timeout=120,
            )
            if code != 0:
                raise RuntimeError(f"Gitea migrate failed: {output}")

            logger.info("LXCInstaller: creating Gitea admin user '%s'", taos_username)
            safe_username = shlex.quote(taos_username)
            safe_email = shlex.quote(taos_email or taos_username + "@localhost")
            safe_password = shlex.quote(admin_password)
            code, output = await containers.exec_in_container(
                incus_name,
                [
                    "su", "-", "git", "-c",
                    f"GITEA_WORK_DIR=/home/git gitea admin user create "
                    f"--admin "
                    f"--username {safe_username} "
                    f"--email {safe_email} "
                    f"--password {safe_password} "
                    f"--must-change-password=false "
                    f"-c /etc/gitea/app.ini",
                ],
                timeout=60,
            )
            if code != 0:
                raise RuntimeError(f"Gitea admin user creation failed: {output}")

        # Step 7: Enable and start service.
        logger.info("LXCInstaller: enabling and starting gitea.service")
        code, output = await containers.exec_in_container(
            incus_name,
            ["bash", "-c", "systemctl daemon-reload && systemctl enable gitea && systemctl start gitea"],
            timeout=60,
        )
        if code != 0:
            raise RuntimeError(f"Failed to start gitea service: {output}")

        # Step 8: Add proxy device (host_port → container:3000).
        # Retry up to 10 times to handle the TOCTOU window between the
        # port probe and the actual bind by incus.  Each failed port is
        # accumulated so the deterministic allocator doesn't hand it out
        # again in the next retry.
        failed_ports: set[int] = set()
        container_port = ui_port or 3000
        proxy_bind_address = install_config.get("proxy_bind_address", "0.0.0.0")
        for _attempt in range(10):
            host_port = allocate_host_port(app_id, exclude=failed_ports)
            logger.info(
                "LXCInstaller: adding proxy device host:%d -> container:%d (attempt %d)",
                host_port, container_port, _attempt + 1,
            )
            res = await containers.add_proxy_device(
                incus_name,
                device_name="gitea-http",
                listen=f"tcp:{proxy_bind_address}:{host_port}",
                connect=f"tcp:127.0.0.1:{container_port}",
            )
            if res.get("success"):
                break
            if "address already in use" not in res.get("output", "").lower():
                raise RuntimeError(
                    f"Failed to add proxy device: {res.get('output', '')}"
                )
            failed_ports.add(host_port)
            logger.warning(
                "LXCInstaller: port %d already in use, retrying", host_port
            )
        else:
            raise RuntimeError("Failed to allocate a free proxy port after 10 attempts")

        # Step 9: Record install metadata.
        install_record = {
            "app_id": app_id,
            "backend": "lxc",
            "container": self._container_name(app_id),
            "host_port": host_port,
            "gitea_version": gitea_version,
            "admin_username": taos_username,
        }
        logger.info("LXCInstaller: install complete — %s", install_record)
        return {"success": True, **install_record}

    async def _install_generic_service(
        self,
        incus_name: str,
        app_id: str,
        install_config: dict,
        service_name: str | None,
        ports: list[int],
        ui_port: int | None,
        ui_path: str,
        state_paths: list[str],
        wait_for_mounts: list[str],
        target_remote: str | None,
        lifecycle: dict | None = None,
        config: "AppConfig | None" = None,
        gpu_pci_addresses: list[str] | None = None,
    ) -> dict:
        """Install a generic service into the container."""
        # Determine the service name for systemd unit
        svc_name = service_name or app_id

        # Create state paths in container
        for path in state_paths:
            code, output = await containers.exec_in_container(
                incus_name,
                ["bash", "-c", f"mkdir -p {shlex.quote(path)}"],
            )
            if code != 0:
                logger.warning("Failed to create state path %s: %s", path, output)

        # Create wait-for-mounts start hook script
        if wait_for_mounts:
            hook_script = self._generate_wait_for_mounts_hook(wait_for_mounts)
            code, output = await containers.exec_in_container(
                incus_name,
                ["bash", "-c", f"cat > /usr/local/bin/taos-wait-for-mounts << 'TAOS_EOF'\n{hook_script}\nTAOS_EOF\nchmod +x /usr/local/bin/taos-wait-for-mounts"],
            )
            if code != 0:
                raise RuntimeError(f"Failed to write wait-for-mounts hook: {output}")

        # Write generic systemd unit
        systemd_unit = self._generate_generic_systemd_unit(svc_name, wait_for_mounts)
        code, output = await containers.exec_in_container(
            incus_name,
            ["bash", "-c", f"cat > /etc/systemd/system/{svc_name}.service << 'TAOS_EOF'\n{systemd_unit}\nTAOS_EOF"],
        )
        if code != 0:
            raise RuntimeError(f"Failed to write systemd unit: {output}")

        # Enable and start service
        logger.info("LXCInstaller: enabling and starting %s.service", svc_name)
        code, output = await containers.exec_in_container(
            incus_name,
            ["bash", "-c", f"systemctl daemon-reload && systemctl enable {svc_name} && systemctl start {svc_name}"],
            timeout=60,
        )
        if code != 0:
            raise RuntimeError(f"Failed to start {svc_name} service: {output}")

        # Add proxy devices for declared ports
        host_port = None
        # Get proxy bind address from install config (default: 0.0.0.0 for backward compatibility)
        proxy_bind_address = install_config.get("proxy_bind_address", "0.0.0.0")
        if ports:
            # Use the first declared port for the primary proxy
            container_port = ports[0]
            failed_ports: set[int] = set()
            for _attempt in range(10):
                host_port = allocate_host_port(app_id, exclude=failed_ports)
                logger.info(
                    "LXCInstaller: adding proxy device host:%d -> container:%d (attempt %d)",
                    host_port, container_port, _attempt + 1,
                )
                res = await containers.add_proxy_device(
                    incus_name,
                    device_name=f"{svc_name}-http",
                    listen=f"tcp:{proxy_bind_address}:{host_port}",
                    connect=f"tcp:127.0.0.1:{container_port}",
                )
                if res.get("success"):
                    break
                if "address already in use" not in res.get("output", "").lower():
                    raise RuntimeError(
                        f"Failed to add proxy device: {res.get('output', '')}"
                    )
                failed_ports.add(host_port)
                logger.warning(
                    "LXCInstaller: port %d already in use, retrying", host_port
                )
            else:
                raise RuntimeError("Failed to allocate a free proxy port after 10 attempts")
        elif ui_port:
            # Fallback to ui_port if no ports declared
            container_port = ui_port
            failed_ports: set[int] = set()
            for _attempt in range(10):
                host_port = allocate_host_port(app_id, exclude=failed_ports)
                logger.info(
                    "LXCInstaller: adding proxy device host:%d -> container:%d (attempt %d)",
                    host_port, container_port, _attempt + 1,
                )
                res = await containers.add_proxy_device(
                    incus_name,
                    device_name=f"{svc_name}-http",
                    listen=f"tcp:{proxy_bind_address}:{host_port}",
                    connect=f"tcp:127.0.0.1:{container_port}",
                )
                if res.get("success"):
                    break
                if "address already in use" not in res.get("output", "").lower():
                    raise RuntimeError(
                        f"Failed to add proxy device: {res.get('output', '')}"
                    )
                failed_ports.add(host_port)
                logger.warning(
                    "LXCInstaller: port %d already in use, retrying", host_port
                )
            else:
                raise RuntimeError("Failed to allocate a free proxy port after 10 attempts")

        # If this is an openai-compatible LLM service, perform health check
        if lifecycle and lifecycle.get("backend_type") == "openai-compatible" and host_port:
            health_ok = await self._wait_for_health(
                proxy_bind_address, host_port, lifecycle
            )
            if not health_ok:
                raise RuntimeError(
                    f"Health check failed for {app_id} after "
                    f"{lifecycle.get('startup_timeout_seconds', 300)}s"
                )

        # Record install metadata.
        install_record = {
            "app_id": app_id,
            "backend": "lxc",
            "container": self._container_name(app_id),
            "host_port": host_port,
            "service_name": svc_name,
            "proxy_bind_address": proxy_bind_address,
        }

        # If this is an openai-compatible LLM service, register the backend
        backend_info = None
        if lifecycle and lifecycle.get("backend_type") == "openai-compatible" and host_port:
            backend_info = await self._register_llm_backend(
                app_id, host_port, proxy_bind_address, lifecycle, config, gpu_pci_addresses
            )
            if backend_info:
                install_record["backend_info"] = backend_info

        logger.info("LXCInstaller: generic install complete — %s", install_record)
        return {"success": True, **install_record}

    def _generate_wait_for_mounts_hook(self, mount_paths: list[str]) -> str:
        """Generate a shell script that waits for host mount paths to exist."""
        mounts_check = " && ".join(f"[ -d {shlex.quote(p)} ]" for p in mount_paths)
        # Use double braces to escape shell variables in the f-string
        return f"""#!/bin/bash
# taOS wait-for-mounts hook
# Waits for declared host mounts to be available before starting the service.

set -e

MAX_WAIT=300  # 5 minutes max wait
INTERVAL=5
ELAPSED=0

echo "Waiting for mounts: {', '.join(mount_paths)}"

while [ $ELAPSED -lt $MAX_WAIT ]; do
    if {mounts_check}; then
        echo "All mounts available"
        exit 0
    fi
    echo "Mounts not ready, waiting ${{INTERVAL}}s... (elapsed: ${{ELAPSED}}s)"
    sleep $INTERVAL
    ELAPSED=$((ELAPSED + INTERVAL))
done

echo "ERROR: Timeout waiting for mounts after ${{MAX_WAIT}}s"
exit 1
"""

    def _generate_generic_systemd_unit(self, service_name: str, wait_for_mounts: list[str]) -> str:
        """Generate a generic systemd unit for the service."""
        wait_hook = ""
        if wait_for_mounts:
            wait_hook = "ExecStartPre=/usr/local/bin/taos-wait-for-mounts\n"

        return f"""[Unit]
Description={service_name} (taOS managed)
After=network.target
{wait_hook}[Service]
RestartSec=2s
Type=simple
ExecStart=/bin/bash -c "echo 'Service {service_name} started; replace ExecStart with actual command' && sleep infinity"
Restart=always

[Install]
WantedBy=multi-user.target
"""

    async def _wait_for_health(
        self,
        proxy_bind_address: str,
        host_port: int,
        lifecycle: dict,
    ) -> bool:
        """Wait for the service to become healthy by polling the health endpoint.

        Uses the lifecycle.health_path (default: /v1/models) and
        lifecycle.startup_timeout_seconds (default: 300s for cold starts).

        Returns True if healthy, False if timeout.
        """
        import asyncio

        import httpx

        health_path = lifecycle.get("health_path", "/v1/models")
        startup_timeout = lifecycle.get("startup_timeout_seconds", 300)

        # Determine the host to check
        if proxy_bind_address == "0.0.0.0":
            check_host = "127.0.0.1"
        else:
            check_host = proxy_bind_address

        url = f"http://{check_host}:{host_port}{health_path}"
        logger.info("Waiting for health check at %s (timeout: %ds)", url, startup_timeout)

        async with httpx.AsyncClient(timeout=10.0) as client:
            start_time = time.monotonic()
            while time.monotonic() - start_time < startup_timeout:
                try:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        logger.info("Health check passed for %s", url)
                        return True
                except Exception as exc:
                    logger.debug("Health check attempt failed: %s", exc)

                await asyncio.sleep(5)

        logger.error("Health check timeout after %ds for %s", startup_timeout, url)
        return False

    async def _register_llm_backend(
        self,
        app_id: str,
        host_port: int,
        proxy_bind_address: str,
        lifecycle: dict,
        config: "AppConfig | None",
        gpu_pci_addresses: list[str] | None = None,
    ) -> dict | None:
        """Register an openai-compatible LLM backend in config.backends.

        Returns the backend entry that was added, or None if config is not provided.
        """
        if config is None:
            return None

        # Determine the bind host for the URL
        # If proxy_bind_address is 0.0.0.0, use 127.0.0.1 for local access
        # Otherwise use the specific bind address
        if proxy_bind_address == "0.0.0.0":
            bind_host = "127.0.0.1"
        else:
            bind_host = proxy_bind_address

        # Build the real URL with the allocated proxy port
        # The service inside the container listens on the declared port (e.g., 8080)
        # The proxy forwards from host:host_port to container:container_port
        # The gateway should connect to host:host_port
        real_url = f"http://{bind_host}:{host_port}/v1"

        backend_name = f"local-{app_id}"
        backend_type = "openai-compatible"

        # Check if backend already exists
        if any(b.get("name") == backend_name for b in config.backends):
            logger.info("LLM backend %s already registered, skipping", backend_name)
            return None

        # Get health check configuration
        health_path = lifecycle.get("health_path", "/v1/models")
        startup_timeout = lifecycle.get("startup_timeout_seconds", 300)

        # Get GPU resource classes from install config
        # The resource classes are gpu-cuda-<n> per GPU card
        gpu_count = len(gpu_pci_addresses or [])
        resource_classes = [f"gpu-cuda-{i}" for i in range(gpu_count)]

        entry = {
            "name": backend_name,
            "type": backend_type,
            "url": real_url,
            "priority": 10,  # High priority for local services
            "enabled": True,
            "auto_manage": lifecycle.get("auto_manage", False),
            "keep_alive_minutes": lifecycle.get("keep_alive_minutes", 0),
            "startup_timeout_seconds": startup_timeout,
            "health_path": health_path,
            "resource_classes": resource_classes,
        }

        if lifecycle.get("start_cmd"):
            entry["start_cmd"] = lifecycle["start_cmd"]
        if lifecycle.get("stop_cmd"):
            entry["stop_cmd"] = lifecycle["stop_cmd"]

        config.backends.append(entry)
        logger.info("Registered LLM backend: %s at %s", backend_name, real_url)

        return entry

    async def _unregister_llm_backend(self, app_id: str, config: "AppConfig | None") -> bool:
        """Unregister an openai-compatible LLM backend from config.backends.

        Returns True if a backend was removed, False otherwise.
        """
        if config is None:
            return False

        backend_name = f"local-{app_id}"
        initial_len = len(config.backends)
        config.backends = [b for b in config.backends if b.get("name") != backend_name]
        removed = len(config.backends) < initial_len
        if removed:
            logger.info("Unregistered LLM backend: %s", backend_name)
        return removed

    async def uninstall(
        self,
        app_id: str,
        target_remote: str | None = None,
        config: "AppConfig | None" = None,
    ) -> dict:
        """Stop and delete the service container.

        Parameters
        ----------
        app_id:
            Catalog app identifier.
        target_remote:
            incus remote name. When set, the container is destroyed on the
            remote host rather than locally.
        config:
            Optional AppConfig instance. When provided, any LLM backend
            registered for this app_id is removed from config.backends.
        """
        container_name = self._container_name(app_id)
        incus_name = f"{target_remote}:{container_name}" if target_remote else container_name
        result = await containers.destroy_container(incus_name)

        # Unregister LLM backend if config provided
        if config is not None:
            await self._unregister_llm_backend(app_id, config)

        return {"success": result["success"], "app_id": app_id}

    async def start(self, app_id: str) -> dict:
        container_name = self._container_name(app_id)
        result = await containers.start_container(container_name)
        return result

    async def stop(self, app_id: str) -> dict:
        container_name = self._container_name(app_id)
        result = await containers.stop_container(container_name)
        return result