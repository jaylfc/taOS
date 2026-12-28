"""mDNS announces only the addresses of real network cards, one per network.

The machines here are made up: a fake /sys tree plus a fake ``ifaddr``.
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tinyagentos.services import mdns_publisher as mp

_ONE_CARD = {
    "eth0": {"card": True, "ips": ["192.168.50.10"]},
    "docker0": {"ips": ["10.201.0.1"]},
    "br-5f2a": {"ips": ["10.202.0.1"], "lower": ["veth1"]},
    "veth1": {},
    "incusbr0": {"ips": ["10.203.0.1"]},
    "incusbr1": {"ips": ["10.204.0.1"]},
    "tailscale0": {"ips": ["10.205.0.7"]},
}


class _Zc:
    instances: list["_Zc"] = []
    broken: set[str] = set()
    #: interface address -> the name the network there makes us take
    renames: dict[str, str] = {}
    #: interface address -> addresses of ours heard answering on that network
    heard: dict[str, list[str]] = {}
    #: interface address -> addresses another machine answers with there
    foreign: dict[str, list[str]] = {}

    def __init__(self, *args, interfaces=None, **kwargs):
        if interfaces and interfaces[0] in _Zc.broken:
            raise OSError("card is down")
        self.interfaces = interfaces
        self.zeroconf = object()
        self.registered: list = []
        self.unregistered: list = []
        self.cooperating: list[bool] = []
        self.closed = False
        _Zc.instances.append(self)

    async def async_register_service(self, info, cooperating_responders=False, **kwargs):
        new = _Zc.renames.get(self.interfaces[0]) if not cooperating_responders else None
        if new:
            info.name = f"{new}.{info.type}"
        self.registered.append(info)
        self.cooperating.append(cooperating_responders)

    async def async_unregister_service(self, info):
        self.unregistered.append(info)

    async def async_close(self):
        self.closed = True


async def _heard(zc, type_, name):
    if zc.interfaces[0] in _Zc.foreign:
        return _Zc.foreign[zc.interfaces[0]]
    found = _Zc.heard.get(zc.interfaces[0], [])
    owners = [
        z for z in _Zc.instances
        if z.interfaces and z.interfaces[0] in found
        and name in [i.name for i in z.registered]
    ]
    return found if owners else []


class _Resolver:
    answers: list[str] = []

    def __init__(self, name):
        self.name = name

    async def async_request(self, zc, timeout):
        return self.name == "taos.local." and bool(_Resolver.answers)

    def parsed_addresses(self):
        return _Resolver.answers


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """Build a made-up machine and return a publisher that runs on it."""
    _Zc.instances, _Zc.broken, _Resolver.answers = [], set(), []
    _Zc.renames, _Zc.heard, _Zc.foreign = {}, {}, {}
    monkeypatch.setattr(mp, "heard_addresses", _heard, raising=False)
    monkeypatch.setattr(mp, "AsyncZeroconf", _Zc)
    monkeypatch.setattr(mp, "AddressResolver", _Resolver)

    def build(interfaces: dict, default_route: str | None) -> mp.MdnsPublisher:
        sys_root = tmp_path / "sys"
        net = sys_root / "class" / "net"
        adapters = []
        for name, spec in interfaces.items():
            (net / name).mkdir(parents=True)
            if spec.get("card"):
                (net / name / "device").mkdir()
            for low in spec.get("lower", []):
                (net / name / f"lower_{low}").symlink_to(Path("..") / low)
            if "master" in spec:
                (net / name / "master").symlink_to(Path("..") / spec["master"])
            ips = [
                SimpleNamespace(ip=ip, network_prefix=spec.get("prefix", 24))
                for ip in spec.get("ips", [])
            ]
            adapters.append(SimpleNamespace(name=name, nice_name=name, ips=ips))
        monkeypatch.setitem(
            sys.modules, "ifaddr", SimpleNamespace(get_adapters=lambda: adapters)
        )
        monkeypatch.setattr(
            mp, "_default_route_ipv4", lambda: default_route, raising=False
        )
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        pub = mp.MdnsPublisher(
            data_dir=data_dir, port=6969, fingerprint="f" * 64, sys_root=sys_root
        )
        return pub

    return build


def _announced() -> dict[str, list[list[str]]]:
    """{interface address: [addresses in each record it registered]}."""
    return {
        ",".join(zc.interfaces or ["ALL"]): [
            [socket.inet_ntoa(a) for a in info.addresses] for info in zc.registered
        ]
        for zc in _Zc.instances
        if zc.registered
    }


def _own_only(*ips: str) -> dict[str, list[list[str]]]:
    return {ip: [[ip], [ip]] for ip in ips}


@pytest.mark.asyncio
async def test_bridges_and_tunnels_are_not_announced(machine):
    pub = machine(_ONE_CARD, "192.168.50.10")
    await pub.start()
    assert _announced() == _own_only("192.168.50.10")


@pytest.mark.asyncio
async def test_lan_bridge_over_a_card_counts_also_through_a_bond(machine):
    pub = machine(
        {
            "br0": {"ips": ["192.168.50.10"], "lower": ["bond0"]},
            "bond0": {"lower": ["eth0"], "master": "br0"},
            "eth0": {"card": True, "master": "bond0"},
            "docker0": {"ips": ["10.201.0.1"]},
        },
        "192.168.50.10",
    )
    await pub.start()
    assert _announced() == _own_only("192.168.50.10")


@pytest.mark.asyncio
async def test_bridge_and_its_port_both_addressed_announce_the_bridge_only(machine):
    pub = machine(
        {
            "br0": {"ips": ["192.168.50.10"], "lower": ["eth0"]},
            "eth0": {"card": True, "master": "br0", "ips": ["192.168.50.11"]},
        },
        "192.168.50.10",
    )
    await pub.start()
    assert _announced() == _own_only("192.168.50.10")


@pytest.mark.asyncio
async def test_two_networks_each_get_only_their_own_address(machine):
    pub = machine(
        {
            "eth0": {"card": True, "ips": ["192.168.50.10"]},
            "eth1": {"card": True, "ips": ["192.168.60.10"]},
            "docker0": {"ips": ["10.201.0.1"]},
        },
        "192.168.50.10",
    )
    await pub.start()
    assert _announced() == _own_only("192.168.50.10", "192.168.60.10")
    first, second = [z for z in _Zc.instances if z.registered]
    assert [i.name for i in first.registered] == [i.name for i in second.registered]
    # Another network may hold the name already: the second card asks there too.
    assert first.cooperating == [False, False]
    assert second.cooperating == [False, False]
    assert pub.active and pub.hostname == "taos.local"
    assert pub.service_instance_name == "taOS._http._tcp.local."
    await pub.stop()
    for zc in (first, second):
        assert len(zc.unregistered) == 2 and zc.closed
    assert not pub.active and pub.service_instance_name is None


_TWO_CARDS = {
    "eth0": {"card": True, "ips": ["192.168.50.10"]},
    "wlan0": {"card": True, "ips": ["192.168.50.11"]},
}


@pytest.mark.asyncio
async def test_two_cards_on_one_network_cooperate(machine):
    pub = machine(_TWO_CARDS, "192.168.50.10")
    _Zc.heard = {"192.168.50.11": ["192.168.50.10"]}
    await pub.start()
    first, second = [z for z in _Zc.instances if z.registered]
    # Our own first announcement must not read as a conflict there.
    assert second.cooperating == [True, True]


@pytest.mark.asyncio
async def test_a_card_whose_listener_cannot_be_bound_is_not_added(machine, monkeypatch):
    pub = machine(_TWO_CARDS, "192.168.50.10")
    monkeypatch.setattr(mp, "hear_only_own_card", lambda zc, ip: False)
    await pub.start()
    # The first is announced anyway: unreachable would be worse.
    assert _announced() == _own_only("192.168.50.10")
    assert _Zc.instances[-1].closed


@pytest.mark.asyncio
async def test_one_failing_card_does_not_stop_the_others(machine):
    pub = machine(
        {
            "eth0": {"card": True, "ips": ["192.168.50.10"]},
            "eth1": {"card": True, "ips": ["192.168.60.10"]},
        },
        "192.168.50.10",
    )
    _Zc.broken = {"192.168.50.10"}
    await pub.start()
    assert _announced() == _own_only("192.168.60.10")
    assert pub.active


@pytest.mark.asyncio
async def test_container_without_a_card_announces_the_default_route(machine):
    pub = machine(
        {"eth0": {"ips": ["10.206.0.5"]}, "docker0": {"ips": ["10.201.0.1"]}},
        "10.206.0.5",
    )
    await pub.start()
    assert _announced() == _own_only("10.206.0.5")


@pytest.mark.asyncio
async def test_card_without_an_address_falls_back_to_the_default_route(machine):
    pub = machine(
        {"eth0": {"card": True}, "tun0": {"ips": ["10.205.0.7"]},
         "docker0": {"ips": ["10.201.0.1"]}},
        "10.205.0.7",
    )
    await pub.start()
    assert _announced() == _own_only("10.205.0.7")


@pytest.mark.asyncio
async def test_no_default_route_still_announces_the_card(machine):
    pub = machine(_ONE_CARD, None)
    await pub.start()
    assert _announced() == _own_only("192.168.50.10")


@pytest.mark.asyncio
async def test_no_card_and_no_default_route_publishes_nothing(machine):
    pub = machine({"docker0": {"ips": ["10.201.0.1"]}}, None)
    await pub.start()
    assert _announced() == {}
    assert not pub.active


@pytest.mark.asyncio
async def test_our_old_announcement_of_every_address_is_still_ours(machine):
    """The collision probe compares against ALL own addresses, or the old
    announcement would look foreign and rename the controller."""
    pub = machine(_ONE_CARD, "192.168.50.10")
    _Resolver.answers = [ip for s in _ONE_CARD.values() for ip in s.get("ips", [])]
    await pub.start()
    assert pub.hostname == "taos.local"
    assert _announced() == _own_only("192.168.50.10")


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform != "linux", reason="Linux socket option")
async def test_real_zeroconf_listener_is_limited_to_its_own_card():
    """Guards the private zeroconf attribute against a library upgrade."""
    from zeroconf.asyncio import AsyncZeroconf

    from tinyagentos.services.lan_addresses import hear_only_own_card

    zc = AsyncZeroconf(interfaces=["127.0.0.1"])
    try:
        sock = zc.zeroconf.engine._listen_socket
        hear_only_own_card(zc, "127.0.0.1")
        device = sock.getsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, 16)
        assert device.rstrip(b"\0") == b"lo"
    finally:
        await zc.async_close()


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [[], ["10.1.0.99"]])
async def test_overlapping_prefixes_alone_are_not_one_network(machine, answer):
    pub = machine(
        {
            "eth0": {"card": True, "ips": ["10.0.0.10"], "prefix": 8},
            "eth1": {"card": True, "ips": ["10.1.0.10"]},
        },
        "10.0.0.10",
    )
    # Nothing of ours answers on eth1: nobody, or another controller.
    _Zc.foreign = {"10.1.0.10": answer}
    await pub.start()
    second = [z for z in _Zc.instances if z.registered][1]
    assert second.cooperating == [False, False]


@pytest.mark.asyncio
async def test_a_card_takes_the_names_of_the_link_it_shares(machine):
    pub = machine(
        {
            "eth0": {"card": True, "ips": ["192.168.50.10"]},
            "eth1": {"card": True, "ips": ["192.168.60.10"]},
            "eth2": {"card": True, "ips": ["192.168.60.11"]},
        },
        "192.168.50.10",
    )
    _Zc.renames = {"192.168.60.10": "taOS-2"}
    _Zc.heard = {"192.168.60.11": ["192.168.60.10"]}
    await pub.start()
    _, second, third = [z for z in _Zc.instances if z.registered]
    assert third.cooperating == [True, True]
    assert [i.name for i in third.registered] == [i.name for i in second.registered]


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform != "linux", reason="Linux socket option")
async def test_real_zeroconf_hears_a_record_on_its_own_link():
    """The probe against the real library: what one instance announces on a
    link, another on the same link is told, with the announced address."""
    from zeroconf import ServiceInfo
    from zeroconf.asyncio import AsyncZeroconf

    name = "taos-probe-test._http._tcp.local."
    first = AsyncZeroconf(interfaces=["127.0.0.1"])
    second = AsyncZeroconf(interfaces=["127.0.0.1"])
    try:
        await (await first.async_register_service(ServiceInfo(
            "_http._tcp.local.", name, addresses=[socket.inet_aton("127.0.0.1")],
            port=6969, server="taos-probe-test.local.",
        )))
        assert await mp.heard_addresses(second, "_http._tcp.local.", name) == ["127.0.0.1"]
        absent = "taos-nobody._http._tcp.local."
        assert await mp.heard_addresses(second, "_http._tcp.local.", absent) == []
    finally:
        await second.async_close()
        await first.async_close()
