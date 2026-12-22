"""mDNS / Bonjour publisher for the taOS controller.

Advertises the running HTTP server on the local network so users on the
same LAN can browse to ``http://taos.local:<port>/`` (or discover taOS
via any Bonjour service browser) without having to know the host's IP.

Uses ``zeroconf.asyncio.AsyncZeroconf`` so registration runs on the event
loop and does not block startup. The ``server`` field on
:class:`zeroconf.ServiceInfo` is what makes ``taos.local`` resolve to the
detected primary LAN IPv4.

This is a *nice-to-have* -- if multicast is disabled, a port is already
bound by another responder, or anything else goes wrong, we log and move
on. The controller's HTTP server is still reachable via its IP address.

Only the addresses of real network cards are announced
(:mod:`tinyagentos.services.lan_addresses`), each on its own network through
its own zeroconf instance.

Coexists fine with a system avahi-daemon: multiple responders on the
same multicast group is normal mDNS behaviour, not a conflict.

If two taOS instances run on the same LAN both claiming ``taos.local``,
zeroconf resolves the collision by suffixing the second one
(``taos-2.local`` etc.). No special-case code needed here -- the library
handles it via ``allow_name_change``.

When the node's hub identity fingerprint is supplied, the publisher also
registers a ``_tinyagentos._tcp`` discovery service (#119) whose TXT
records carry the controller URL, that fingerprint, and the hardware
tier, so fresh workers on the LAN can find this controller instead of
asking the user to type its URL. Workers browse for it with
``tinyagentos.worker.discovery``; the service type and TXT key constants
live here so publisher and browser cannot drift apart.

"""
import asyncio
import logging
import re
import secrets
import socket
from pathlib import Path

from zeroconf import AddressResolver, IPVersion, ServiceInfo
from zeroconf.asyncio import AsyncServiceInfo, AsyncZeroconf

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.services.lan_addresses import (
    hear_only_own_card,
    published_ipv4,
    same_network,
)

logger = logging.getLogger(__name__)

_SERVICE_TYPE = "_http._tcp.local."

# Worker discovery (#119): the service fresh workers browse for, and the
# TXT keys its records carry. Shared with tinyagentos.worker.discovery.
DISCOVERY_SERVICE_TYPE = "_tinyagentos._tcp.local."
TXT_KEY_URL = "url"
TXT_KEY_FINGERPRINT = "fingerprint"
TXT_KEY_TIER = "tier"

_HOSTNAME_PATTERN = re.compile(r"^taos(-[a-z0-9]{4})?\.local\.$")


def _default_route_ipv4() -> str | None:
    """The address the default route leaves from (a UDP connect, nothing sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError as exc:
        # No default route (offline LAN, gateway-less switch).
        logger.debug("mDNS: default-route probe failed: %s", exc)
        return None


def _detect_primary_ipv4() -> list[str]:
    """Return all non-loopback, non-link-local IPv4 addresses.

    Tries the kernel's default-route probe first (a UDP connect to 8.8.8.8
    with no packets sent) and includes the result first when it matches an
    ifaddr address.  Falls back to ``ifaddr.get_adapters()`` which
    enumerates every interface without requiring network I/O, so the
    service still publishes on hosts with no default route.
    """
    primary = _default_route_ipv4()

    try:
        import ifaddr
    except ImportError:
        return [primary] if primary else []

    addrs: list[str] = []
    for adapter in ifaddr.get_adapters():
        for ip_entry in adapter.ips:
            ip = ip_entry.ip
            if not isinstance(ip, str):
                continue
            parts = ip.split(".")
            if len(parts) != 4:
                continue
            if parts[0] == "127":
                continue
            if parts[0] == "169" and parts[1] == "254":
                continue
            addrs.append(ip)

    if primary and primary in addrs:
        addrs.remove(primary)
        addrs.insert(0, primary)
    elif primary:
        addrs.insert(0, primary)
    return addrs


async def choose_hostname(zc: AsyncZeroconf, data_dir: Path, own_ips: list[str]) -> str:
    """Choose a stable mDNS hostname, probing for collisions.

    1. If <data_dir>/mdns_hostname exists and holds a valid name
       (regex ^taos(-[a-z0-9]{4})?\\.local\\.$), use it unchanged.
    2. Else probe for "taos.local.": if another host owns it, pick
       "taos-<4 random [a-z0-9]>.local." and probe that too, retry up
       to 5 times on collision.
    3. Write the chosen name to <data_dir>/mdns_hostname (atomic write).
    4. Probe failures (exceptions, multicast off) do NOT block startup:
       return "taos.local." for this boot and persist NOTHING. The next
       boot will re-probe. Successful probes still persist exactly as now.
    """
    hostname_file = data_dir / "mdns_hostname"
    own_ips_set = set(own_ips)

    # 1. Check for persisted valid hostname
    if hostname_file.exists():
        try:
            persisted = hostname_file.read_text(encoding="utf-8").strip()
            if _HOSTNAME_PATTERN.match(persisted):
                logger.info("mDNS: using persisted hostname %s", persisted)
                return persisted
            else:
                logger.warning("mDNS: persisted hostname %r invalid, will re-probe", persisted)
        except OSError as exc:
            logger.warning("mDNS: failed to read persisted hostname: %s", exc)

    # 2. Probe for taos.local. first
    candidate = "taos.local."
    for attempt in range(5):
        try:
            resolver = AddressResolver(candidate)
            found = await resolver.async_request(zc.zeroconf, 1500)
            if found:
                resolved_ips = set(resolver.parsed_addresses())
                foreign_ips = resolved_ips - own_ips_set
                if foreign_ips:
                    logger.info(
                        "mDNS: %s owned by foreign IP(s) %s, trying suffix",
                        candidate,
                        ", ".join(sorted(foreign_ips)),
                    )
                    # Generate a new candidate with random suffix
                    suffix = "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(4))
                    candidate = f"taos-{suffix}.local."
                    continue
                else:
                    # Only our own IPs - this hostname is ours
                    logger.info("mDNS: %s resolves to our own IP(s), claiming it", candidate)
                    break
            else:
                # No one answered - hostname is available
                logger.info("mDNS: %s available, claiming it", candidate)
                break
        except Exception as exc:
            # Probe failed (multicast disabled, etc.) - log and fall back
            # Return immediately without persisting so next boot re-probes
            logger.warning("mDNS: probe for %s failed: %s, falling back", candidate, exc)
            return "taos.local."

    # 3. Write chosen name atomically (off the event loop)
    try:
        await asyncio.to_thread(atomic_write_text, hostname_file, candidate + "\n")
        logger.info("mDNS: wrote hostname %s to %s", candidate, hostname_file)
    except OSError as exc:
        logger.warning("mDNS: failed to write hostname file: %s", exc)

    return candidate


async def heard_addresses(zc, type_: str, name: str) -> list[str]:
    """The IPv4 addresses answered for ``name`` on ``zc``'s network, or none."""
    await zc.zeroconf.async_wait_for_start()
    info = AsyncServiceInfo(type_, name)
    if await info.async_request(zc.zeroconf, 1500):
        return info.parsed_addresses(IPVersion.V4Only)
    return []


class MdnsPublisher:
    """Publishes the controller as ``_http._tcp`` on the local network."""

    def __init__(
        self,
        *,
        data_dir: Path,
        service_name: str = "taOS",
        port: int,
        controller_url: str | None = None,
        fingerprint: str | None = None,
        tier: str | None = None,
        advertise_tier: bool = True,
        sys_root: Path = Path("/sys"),
    ) -> None:
        self._sys_root = sys_root
        self._data_dir = data_dir
        self._service_name = service_name
        self._port = port
        # Discovery service (#119) inputs. The fingerprint is the node's
        # hub identity (tinyagentos.hub.identity.signing_fingerprint) --
        # the same identity the peer channel pins -- never a fresh key.
        # Without a fingerprint there is nothing trustworthy to advertise,
        # so the discovery service is only registered when one is given.
        self._controller_url = controller_url
        self._fingerprint = fingerprint
        self._tier = tier
        # The tier reveals the hardware profile to anyone on the LAN.
        # advertise_tier=False keeps it out of the TXT records; the URL
        # and fingerprint -- what pairing actually needs -- still go out.
        self._advertise_tier = advertise_tier
        # One (zeroconf instance, registered records) pair per announced card.
        self._links: list[tuple[AsyncZeroconf, list[ServiceInfo]]] = []
        self._active = False
        self._chosen_hostname: str = "taos.local."
        self._service_instance_name: str | None = None

    def _discovery_service_info(self, addresses: list[str]) -> ServiceInfo:
        """Build the ``_tinyagentos._tcp`` record advertising this node."""
        properties = {
            TXT_KEY_URL: self._controller_url
            or f"http://{self._chosen_hostname.rstrip('.')}:{self._port}",
            TXT_KEY_FINGERPRINT: self._fingerprint or "",
        }
        if self._tier and self._advertise_tier:
            properties[TXT_KEY_TIER] = self._tier
        return ServiceInfo(
            DISCOVERY_SERVICE_TYPE,
            f"{self._service_name}.{DISCOVERY_SERVICE_TYPE}",
            addresses=[socket.inet_aton(ip) for ip in addresses],
            port=self._port,
            properties=properties,
            server=self._chosen_hostname,
        )

    @property
    def hostname(self) -> str:
        """The chosen hostname without trailing dot (e.g. 'taos.local')."""
        return self._chosen_hostname.rstrip(".")

    @property
    def service_instance_name(self) -> str | None:
        """The service instance name as finally registered by zeroconf."""
        return self._service_instance_name

    @property
    def active(self) -> bool:
        """True once the service is registered and not yet stopped."""
        return self._active

    async def start(self) -> None:
        """Register the service. Never raises into the caller."""
        try:
            addresses = _detect_primary_ipv4()
            if not addresses:
                logger.warning(
                    "mDNS: skipping publish — no LAN IPv4 detected"
                )
                return

            # Choose hostname before building ServiceInfo
            zc = AsyncZeroconf()
            try:
                self._chosen_hostname = await choose_hostname(zc, self._data_dir, addresses)
            except Exception:
                # choose_hostname should never raise, but belt-and-braces
                logger.exception("mDNS: choose_hostname failed, using taos.local.")
                self._chosen_hostname = "taos.local."
            finally:
                await zc.async_close()

            announce = published_ipv4(
                addresses, _default_route_ipv4(), self._sys_root
            )
            if not announce:
                logger.warning(
                    "mDNS: skipping publish: no network card or default route"
                )
                return
            for ip in announce:
                try:
                    await self._publish_on(ip)
                except Exception:
                    logger.exception("mDNS: publish on %s failed", ip)
        except Exception:
            logger.exception("mDNS: publish failed — continuing without")
            self._active = False

    async def _link_heard_on(self, zc, ip: str) -> list[ServiceInfo] | None:
        """The records of an earlier card that answers on this card's network.

        Overlapping prefixes are no proof of one network, so the record has to
        be heard here, with that card's address and no other.
        """
        links = {socket.inet_ntoa(r[0].addresses[0]): r for _, r in self._links}
        for address, records in links.items():
            if not same_network(address, ip):
                continue
            heard = await heard_addresses(zc, records[0].type, records[0].name)
            if heard and set(heard) <= set(links):
                return links[heard[0]]
        return None

    async def _publish_on(self, ip: str) -> None:
        """Announce one card's address on that card's network only."""
        zc = AsyncZeroconf(interfaces=[ip])
        try:
            # An unbound listener answers other cards' queries too. One card
            # is still announced then; unreachable would be worse.
            if not hear_only_own_card(zc, ip) and self._links:
                raise OSError("listener not bound to its card")
            # On a network an earlier card already serves, those records are
            # our own: without cooperating_responders zeroconf would take them
            # for a conflict. On any other network the normal conflict check
            # runs, as another controller may hold the name there.
            shared = await self._link_heard_on(zc, ip)
            ours = shared is not None
            known = shared or (self._links[0][1] if self._links else [])
            earlier = {i.type: i.name for i in known}
            info = ServiceInfo(
                _SERVICE_TYPE,
                earlier.get(_SERVICE_TYPE, f"{self._service_name}.{_SERVICE_TYPE}"),
                addresses=[socket.inet_aton(ip)],
                port=self._port,
                properties={"path": "/"},
                server=self._chosen_hostname,
            )
            await zc.async_register_service(
                info,
                allow_name_change=True,
                cooperating_responders=ours,
            )
        except Exception:
            # Registration can fail after the sockets exist: close them.
            try:
                await zc.async_close()
            except Exception:
                logger.exception("mDNS: cleanup after failed register also failed")
            raise
        records = [info]
        self._links.append((zc, records))
        self._service_instance_name = self._links[0][1][0].name
        self._active = True
        logger.info(
            "mDNS: published %s at http://%s:%d/ (ip=%s)",
            self._service_name,
            self._chosen_hostname.rstrip("."),
            self._port,
            ip,
        )
        if not self._fingerprint:
            return
        # Add-on to the _http publish: a failure here must not take the
        # working registration down with it.
        try:
            discovery = self._discovery_service_info([ip])
            discovery_name = earlier.get(DISCOVERY_SERVICE_TYPE)
            if discovery_name:
                discovery.name = discovery_name
            await zc.async_register_service(
                discovery,
                allow_name_change=True,
                cooperating_responders=ours and discovery_name is not None,
            )
            records.append(discovery)
            logger.info(
                "mDNS: published discovery service %s (fingerprint=%s..., tier=%s)",
                DISCOVERY_SERVICE_TYPE,
                self._fingerprint[:8],
                self._tier or "unknown",
            )
        except Exception:
            logger.exception(
                "mDNS: discovery service publish failed -- continuing without"
            )

    async def stop(self) -> None:
        """Unregister and close. No-op if start() failed."""
        if not self._active:
            return
        try:
            for zc, records in self._links:
                # Each step is attempted independently: one failing
                # unregister must not skip the others, or a close.
                for info in reversed(records):
                    try:
                        await zc.async_unregister_service(info)
                    except Exception:
                        logger.exception("mDNS: unregister of %s failed", info.type)
                try:
                    await zc.async_close()
                except Exception:
                    logger.exception("mDNS: close failed")
        finally:
            self._active = False
            self._links = []
            self._service_instance_name = None
