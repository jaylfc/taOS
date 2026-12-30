"""tests/fast_routes.py must give every test the app FastAPI itself would give."""
from __future__ import annotations

import gc
import weakref

import fast_routes
import pytest
from fastapi import APIRouter, Depends, FastAPI, WebSocket
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import Mount

from tinyagentos.app import create_app


def _name(function) -> str:
    """By name: a function made inside create_app is another object in every app."""
    return f"{getattr(function, '__module__', '')}.{getattr(function, '__qualname__', repr(function))}"


def _calls(dependant) -> tuple:
    return (_name(dependant.call), dependant.path, tuple(_calls(d) for d in dependant.dependencies))


def _shape(route) -> tuple:
    names = (
        "path", "path_format", "name", "methods", "status_code", "response_model", "response_class", "tags",
        "deprecated", "operation_id", "include_in_schema", "unique_id", "responses", "strict_content_type",
    )
    dependant = getattr(route, "dependant", None)
    return (type(route), _name(route.endpoint), tuple(repr(getattr(route, n, None)) for n in names), _calls(dependant) if dependant else None)


def test_a_mounted_app_is_the_one_fastapi_builds(tmp_data_dir):
    create_app(data_dir=tmp_data_dir)
    fast = create_app(data_dir=tmp_data_dir)
    with fast_routes.the_normal_way():
        real = create_app(data_dir=tmp_data_dir)
    assert len(real.routes) > 1000
    kept = [_shape(r) for r in real.routes if not isinstance(r, Mount)]
    assert [_shape(r) for r in fast.routes if not isinstance(r, Mount)] == kept
    assert fast.openapi() == real.openapi()


def test_the_second_app_is_not_analysed_again(tmp_data_dir, monkeypatch):
    create_app(data_dir=tmp_data_dir)
    built = []
    plain = APIRoute.__init__

    def counted(self, *args, **more):
        built.append(args)
        plain(self, *args, **more)

    monkeypatch.setattr(APIRoute, "__init__", counted)
    app = create_app(data_dir=tmp_data_dir)
    assert len(app.routes) > 1000
    assert len(built) < 100


@pytest.fixture
def router():
    def who():
        return "real"

    r = APIRouter()
    r.who = who

    @r.get("/who")
    def http(name: str = Depends(who)):
        return name

    async def ws(socket: WebSocket, name: str = Depends(who)):
        await socket.accept()
        await socket.send_text(name)
        await socket.close()

    # Resolved here: with postponed annotations FastAPI cannot see a local name.
    ws.__annotations__ = {"socket": WebSocket, "name": str}
    r.add_api_websocket_route("/ws", ws)
    return r


def _app(router, **more) -> FastAPI:
    app = FastAPI()
    app.include_router(router, **more)
    return app


def _answers(app) -> tuple:
    client = TestClient(app)
    with client.websocket_connect("/ws") as socket:
        return client.get("/who").json(), socket.receive_text()


def test_an_override_stays_with_its_app(router):
    apps = [_app(router) for _ in range(3)]
    apps[0].dependency_overrides[router.who] = lambda: "first"
    apps[2].dependency_overrides[router.who] = lambda: "third"
    assert [_answers(a) for a in apps] == [("first", "first"), ("real", "real"), ("third", "third")]


def test_another_dependency_or_a_new_route_is_seen(router):
    seen = []
    _app(router)
    TestClient(_app(router, dependencies=[Depends(lambda: seen.append(1))])).get("/who")
    assert seen == [1]
    router.get("/late")(lambda: "late")
    assert TestClient(_app(router)).get("/late").json() == "late"


def test_startup_steps_run_as_often_as_with_fastapi(router):
    started = []
    router.on_startup.append(lambda: started.append(1))

    def runs() -> int:
        started.clear()
        with TestClient(_app(router)):
            pass
        return len(started)

    with fast_routes.the_normal_way():
        real = runs()
    assert real > 0
    assert [runs(), runs()] == [real, real]


def test_an_app_no_test_holds_is_let_go(router):
    app = _app(router)
    gone = weakref.ref(app)
    del app
    gc.collect()
    assert gone() is None
