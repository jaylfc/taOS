"""Lazy proxy ports: nobody else's claim is ever taken, and moves are safe."""

from __future__ import annotations

import socket
import sys
from urllib.parse import urlparse

import pytest
import yaml

from tinyagentos.app import create_app
from tinyagentos.lazy_backend_wiring import build_lazy_proxies
from tinyagentos.lazy_proxy_port import _port_free, url_with_port


def _free_safe_port(skip: set[int] = frozenset()) -> int:
    for port in range(31000, 32768):
        if port not in skip and _port_free(port):
            return port
    raise RuntimeError("no free port")


def _lazy(name: str, public: int, private: int) -> dict:
    return {
        "name": name,
        "type": "sd-cpp",
        "url": f"http://127.0.0.1:{public}",
        "enabled": True,
        "lazy": {
            "start_cmd": f"{sys.executable} -V",
            "backend_url": f"http://127.0.0.1:{private}",
        },
    }


def test_two_lazy_backends_sharing_a_public_port_get_distinct_ports():
    public = _free_safe_port()
    entries = [_lazy("a", public, 9101), _lazy("b", public, 9102)]
    proxies = build_lazy_proxies(entries)
    ports = [proxies["a"]._proxy_port, proxies["b"]._proxy_port]
    assert len(set(ports)) == 2, ports
    assert public not in ports
    assert [urlparse(e["url"]).port for e in entries] == ports


@pytest.mark.parametrize("lazy_first", [True, False])
def test_lazy_proxy_never_takes_a_non_lazy_backends_port(lazy_first):
    public = _free_safe_port()
    lazy = _lazy("a", public, 9101)
    plain = {"name": "p", "type": "llama-cpp", "url": f"http://127.0.0.1:{public}"}
    entries = [lazy, plain] if lazy_first else [plain, lazy]
    proxies = build_lazy_proxies(entries)
    assert proxies["a"]._proxy_port != public
    assert urlparse(lazy["url"]).port == proxies["a"]._proxy_port
    assert urlparse(plain["url"]).port == public


def test_port_in_time_wait_counts_as_free():
    """A restart right after the proxy served a connection keeps its port."""
    port = _free_safe_port()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(1)
    client = socket.create_connection(("127.0.0.1", port))
    conn, _ = server.accept()
    conn.close()  # the server closes first, so its side holds TIME_WAIT
    assert client.recv(1) == b""
    client.close()
    server.close()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as plain:
        with pytest.raises(OSError):
            plain.bind(("127.0.0.1", port))
    assert _port_free(port)


def test_port_with_a_listener_is_not_free():
    port = _free_safe_port()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
        held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        held.bind(("127.0.0.1", port))
        held.listen(1)
        assert not _port_free(port)


def test_moving_a_port_keeps_url_credentials():
    moved = url_with_port("http://user:pw@127.0.0.1:9000/v1", 31000)
    assert moved == "http://user:pw@127.0.0.1:31000/v1"


def test_knowledge_consumers_see_the_allocated_port(tmp_path):
    """The URL captured by Knowledge ingest is the one the proxy will bind."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "config.yaml").write_text(
        yaml.safe_dump({
            "server": {"host": "127.0.0.1", "port": 6969},
            "backends": [_lazy("first-lazy", 9000, 9101)],
        })
    )
    app = create_app(data_dir=data_dir)
    ingest = app.state.ingest_pipeline
    for url in (ingest._llm_base_url, ingest._category_engine._llm_url):
        assert 30000 <= urlparse(url).port <= 32767, url
