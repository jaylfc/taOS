"""Every proxy must deny EVERY cookie taOS itself issues, not just taos_session.

The defect this file exists to prevent: four independent proxies each carried
their own hand-written list of cookies to strip, and between them those lists
named exactly two of the five cookies taOS issues. So a real signed-in browser
relayed this origin's ``csrf_token`` -- plus ``taos_browser``, an httponly
session id bound to a user_id -- to taos.my and to *untrusted container app*
backends on every proxied request.

``csrf_token`` is the sharp one. ``middleware/csrf.py`` sets it
``httponly=False`` on purpose (the SPA must read it), so it is a readable,
origin-wide secret whose ONLY job is proving same-origin. Handing it to an
upstream hands over exactly what satisfies ``verify_csrf``.

The old tests could not catch this: they asserted the relayed Cookie header was
empty while driving a test client that carried no ``csrf_token`` cookie at all
-- a caller that does not exist in production. A test whose client holds only
one of the cookies CANNOT fail on a leak of the other, which is how this stayed
invisible. Every test below therefore hands the proxy a header holding ALL of
them and asserts NONE survives.
"""

import ast
import pathlib

import pytest

from tinyagentos.issued_cookies import TAOS_ISSUED_COOKIES
from tinyagentos.routes import account_proxy, service_proxy, shortcut_proxy, userspace_apps

# A header shaped like the one a real signed-in browser sends: every cookie taOS
# issues, plus one that genuinely belongs upstream and MUST survive. The
# upstream cookie is the discriminator -- an implementation that simply dropped
# the Cookie header wholesale would pass a "nothing leaked" assertion while
# breaking every proxied login.
_UPSTREAM = "upstream_sess=keepme"
_BROWSER_HEADER = "; ".join(
    [f"{name}=leaked-{name}" for name in sorted(TAOS_ISSUED_COOKIES)] + [_UPSTREAM]
)


def _assert_no_taos_cookie_survives(relayed: str | None) -> None:
    """No taOS-issued cookie may appear in *relayed*, and upstream must remain."""
    assert relayed is not None, "proxy dropped the Cookie header entirely"
    for name in TAOS_ISSUED_COOKIES:
        assert name not in relayed, (
            f"{name} was relayed upstream: {relayed!r}. Every cookie taOS issues "
            f"is controller-scoped and must never leave this origin."
        )
    assert _UPSTREAM in relayed, (
        f"the upstream cookie was dropped: {relayed!r}. Stripping controller "
        f"cookies must not break cookies that legitimately belong upstream."
    )


def test_account_proxy_denies_every_taos_cookie():
    """account_proxy -> taos.my. Its docstring claimed 'only the cookies that
    belong upstream are forwarded'; it forwarded everything but taos_session."""
    _assert_no_taos_cookie_survives(
        account_proxy._strip_local_session_cookie(_BROWSER_HEADER)
    )


def test_service_proxy_denies_every_taos_cookie():
    _assert_no_taos_cookie_survives(service_proxy._strip_taos_cookies(_BROWSER_HEADER))


def test_userspace_apps_denies_every_taos_cookie():
    """The worst of the four by the code's own word: the backend here is an
    'untrusted container-app backend'."""
    _assert_no_taos_cookie_survives(
        userspace_apps._strip_taos_session_cookie(_BROWSER_HEADER)
    )


def test_shortcut_proxy_denies_every_taos_cookie():
    filtered = shortcut_proxy._filter_proxy_headers({"Cookie": _BROWSER_HEADER})
    _assert_no_taos_cookie_survives(filtered.get("Cookie"))


@pytest.mark.parametrize(
    "strip",
    [
        pytest.param(account_proxy._strip_local_session_cookie, id="account_proxy"),
        pytest.param(service_proxy._strip_taos_cookies, id="service_proxy"),
        pytest.param(userspace_apps._strip_taos_session_cookie, id="userspace_apps"),
    ],
)
def test_taos_only_header_relays_nothing(strip):
    """When the browser holds ONLY taOS cookies, the proxy must send no Cookie
    header at all rather than an empty or comma-noise one."""
    only_taos = "; ".join(f"{n}=x" for n in sorted(TAOS_ISSUED_COOKIES))
    assert not strip(only_taos)


def test_every_proxy_shares_one_deny_list():
    """Four hand-written lists is what let them drift apart in the first place.

    This asserts identity with the shared set, not mere equality of contents, so
    a future edit that re-forks a local copy fails here even if it happens to
    start with the same names.
    """
    for module, attr in [
        (service_proxy, "_STRIPPED_COOKIES"),
        (userspace_apps, "_PROXY_STRIPPED_COOKIES"),
        (shortcut_proxy, "_STRIPPED_PROXY_COOKIES"),
    ]:
        assert getattr(module, attr) is TAOS_ISSUED_COOKIES, (
            f"{module.__name__}.{attr} is a private copy, not the shared "
            f"TAOS_ISSUED_COOKIES set -- that is how the lists drifted apart."
        )


def _module_constants(tree: ast.Module) -> dict[str, str]:
    """Module-level ``NAME = "literal"`` assignments, annotated or not."""
    consts: dict[str, str] = {}
    for node in tree.body:
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        value = getattr(node, "value", None)
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            consts.update({t.id: value.value for t in targets if isinstance(t, ast.Name)})
    return consts


# Methods of ours that happen to be called set_cookie: they write the browser
# app's encrypted store and set nothing on this origin.
_NOT_A_RESPONSE = {"cookie_store"}


def _cookie_names_the_code_issues(pkg: pathlib.Path) -> set[str]:
    """Every cookie name passed to a ``set_cookie`` call under *pkg*.

    The name is a literal, a constant of the module, or a constant of another
    module (``console_secret.COOKIE_NAME``, how ``taos_console`` stayed out of
    the list). A name that cannot be resolved FAILS the scan: a cookie nobody
    can name is one nobody has put on the list.
    """
    trees = {}
    for path in pkg.rglob("*.py"):
        try:
            trees[path] = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:  # pragma: no cover - the package parses
            continue
    consts = {path: _module_constants(tree) for path, tree in trees.items()}
    by_module: dict[str, dict[str, str]] = {}
    for path, found in consts.items():
        by_module.setdefault(path.stem, {}).update(found)

    names: set[str] = set()
    for path, tree in trees.items():
        imported = {
            alias.asname or alias.name: by_module.get((node.module or "").rsplit(".", 1)[-1], {}).get(alias.name)
            for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
            if called != "set_cookie":
                continue
            if isinstance(func, ast.Attribute) and getattr(func.value, "id", "") in _NOT_A_RESPONSE:
                continue
            # Both call shapes in the tree: positional name, or key="name".
            arg: ast.expr | None = node.args[0] if node.args else None
            if arg is None:
                arg = next((kw.value for kw in node.keywords if kw.arg == "key"), None)
            name = None
            if isinstance(arg, ast.Constant):
                name = arg.value
            elif isinstance(arg, ast.Name):
                name = consts[path].get(arg.id) or imported.get(arg.id)
            elif isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name):
                name = by_module.get(arg.value.id, {}).get(arg.attr)
            assert isinstance(name, str), (
                f"{path}:{node.lineno}: cannot tell which cookie this sets. Use a literal or a "
                f"module constant, and put the name in TAOS_ISSUED_COOKIES."
            )
            names.add(name)
    return names


def test_deny_list_covers_every_cookie_the_code_issues():
    """Drift guard: a cookie added tomorrow must not silently start leaking.

    Scans every ``set_cookie`` call in the package for the name it issues and
    asserts the deny-list already covers it. This is the check whose absence
    let csrf_token, taos_browser and taos_cs leak -- each was added long after
    the four strip lists were written, and nothing forced anyone back here.
    """
    pkg = pathlib.Path(__file__).resolve().parent.parent / "tinyagentos"
    found = _cookie_names_the_code_issues(pkg)

    # The scanner must be able to SEE something, or an empty result would make
    # this test vacuously green -- the exact failure mode this suite is about.
    # All shapes are named on purpose: taos_session is a literal at its call
    # site, csrf_token is a module constant, taos_console a constant of
    # another module. Asserting only the literal one
    # would pass identically with constant resolution removed, so it could not
    # fail on the defect that resolution exists to fix.
    for shape, name in [("literal", "taos_session"), ("module constant", "csrf_token"),
                        ("constant of another module", "taos_console")]:
        assert name in found, (
            f"scanner found no {name} ({shape} call shape) among {sorted(found)}; "
            f"it is broken, not the tree. An empty or partial scan would pass "
            f"this test while proving nothing."
        )

    leaking = found - TAOS_ISSUED_COOKIES
    assert not leaking, (
        f"these cookies are issued by taOS but absent from TAOS_ISSUED_COOKIES, "
        f"so every proxy will relay them upstream: {sorted(leaking)}"
    )


def test_the_scanner_resolves_a_name_held_in_a_constant(tmp_path):
    """The scanner must cover the call shape ``csrf_token`` actually uses.

    The sibling test above runs against the real tree, where a regression in
    constant resolution shows up as a missing name. This one pins the
    behaviour in isolation: a literal-only scanner returns just the literal
    cookie here and fails, which is precisely how ``csrf_token`` stayed
    invisible to this guard.
    """
    (tmp_path / "constant_named.py").write_text(
        '_COOKIE_NAME = "held_in_a_constant"\n'
        "def f(response, token):\n"
        "    response.set_cookie(_COOKIE_NAME, token, httponly=False)\n"
    )
    (tmp_path / "literal_named.py").write_text(
        "def g(response, token):\n"
        '    response.set_cookie("held_as_a_literal", token)\n'
    )
    (tmp_path / "kwarg_named.py").write_text(
        "def h(response, token):\n"
        '    response.set_cookie(key="held_as_a_kwarg", value=token)\n'
    )

    (tmp_path / "attribute_named.py").write_text(
        "import held\nfrom held import OTHER as O\n"
        "def k(response, token):\n"
        "    response.set_cookie(held.NAME, token)\n"
        "    response.set_cookie(O, token)\n"
    )
    (tmp_path / "held.py").write_text('NAME = "held_elsewhere"\nOTHER = "imported"\n')

    assert _cookie_names_the_code_issues(tmp_path) == {
        "held_in_a_constant",
        "held_as_a_literal",
        "held_as_a_kwarg",
        "held_elsewhere",
        "imported",
    }


def test_a_cookie_the_scanner_cannot_name_fails(tmp_path):
    (tmp_path / "computed.py").write_text(
        "def f(response, name):\n    response.set_cookie(name, 'x')\n"
    )
    with pytest.raises(AssertionError, match="cannot tell which cookie"):
        _cookie_names_the_code_issues(tmp_path)
