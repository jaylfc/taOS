"""taosctl storage: the CLI twins of the storage API routes."""
from tinyagentos.cli.taosctl.__main__ import build_parser


class FakeClient:
    def __init__(self):
        self.calls = []

    def get(self, path, params=None):
        self.calls.append(("GET", path, None))
        return {}

    def post(self, path, body=None, params=None, json=None):
        self.calls.append(("POST", path, json if json is not None else body))
        return {}

    def put(self, path, body=None, json=None):
        self.calls.append(("PUT", path, json if json is not None else body))
        return {}


def _run(argv):
    args = build_parser().parse_args(argv)
    client = FakeClient()
    args.func(args, client)
    return client.calls


def test_list():
    assert _run(["storage", "list"]) == [("GET", "/api/storage/areas", None)]


def test_adopt():
    calls = _run(["storage", "adopt", "6666-7777", "--name", "Travel", "--content", "models,backups"])
    assert calls == [("POST", "/api/storage/areas/6666-7777/adopt",
                      {"name": "Travel", "content": ["models", "backups"]})]


def test_set_home():
    calls = _run(["storage", "set-home", "models", "6666-7777"])
    assert calls == [("PUT", "/api/storage/content/models", {"area_id": "6666-7777"})]


def test_content():
    assert _run(["storage", "content"]) == [("GET", "/api/storage/content", None)]
