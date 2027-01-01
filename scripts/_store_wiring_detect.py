"""How check_store_wiring.py decides that a store class is wired."""
from __future__ import annotations

import ast
import re
from pathlib import Path


def _is_wired_ast(app_py_content: str, class_name: str) -> bool:
    """Return True if class_name is instantiated and assigned to app.state.

    Handles:
      app.state.X = ClassName(...)
      x = ClassName(...); app.state.X = x
      x = ClassName(...); y = x; app.state.Y = y
    """
    try:
        tree = ast.parse(app_py_content)
    except SyntaxError:
        return False

    instance_vars: set[str] = set()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Name) and func.id == class_name:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        instance_vars.add(target.id)

    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                if isinstance(node.value, ast.Name) and node.value.id in instance_vars:
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id not in instance_vars:
                            instance_vars.add(target.id)
                            changed = True

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not isinstance(target, ast.Attribute):
                continue
            if not (isinstance(target.value, ast.Name) and target.value.id == "app" and target.attr == "state"):
                continue
            if isinstance(node.value, ast.Call):
                func = node.value.func
                if isinstance(func, ast.Name) and func.id == class_name:
                    return True
            if isinstance(node.value, ast.Name) and node.value.id in instance_vars:
                return True

    return False


def _is_wired_in_app_py(app_py_content: str, class_name: str) -> tuple[bool, str]:
    ast_ok = _is_wired_ast(app_py_content, class_name)
    if ast_ok:
        return True, "AST"
    code_only = re.sub(r"#.*", "", app_py_content)
    name_ok = bool(re.search(rf"\b{re.escape(class_name)}\b", code_only))
    if name_ok:
        return True, "name-level-fallback"
    return False, "unwired"


def _on_app_state(target: ast.expr) -> bool:
    """True for the target ``app.state.<name>``."""
    return isinstance(target, ast.Attribute) and ast.unparse(target.value) == "app.state"


def is_wired_through_helper(app_py_content: str, class_name: str, repo_root: Path) -> bool:
    """Return True if a helper module that app.py calls wires *class_name*.

    Counted are only functions that app.py imports from ``tinyagentos`` AND
    calls. Among those of one module the class must be built, and what was
    built must be assigned to ``app.state``: in the same function, or in
    another called one under the same variable name. Naming the class is not
    enough, so a helper that builds a store and drops it stays a violation.
    """
    try:
        tree = ast.parse(app_py_content)
    except SyntaxError:
        return False
    nodes = list(ast.walk(tree))
    calls = {n.func.id for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    for node in nodes:
        if not isinstance(node, ast.ImportFrom) or not (node.module or "").startswith("tinyagentos."):
            continue
        called = {a.name for a in node.names if (a.asname or a.name) in calls}
        module = repo_root / (node.module.replace(".", "/") + ".py")
        if not called or not module.is_file():
            continue
        assigns = [
            n for f in ast.parse(module.read_text(encoding="utf-8")).body
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name in called
            for n in ast.walk(f) if isinstance(n, ast.Assign)
        ]
        built = [n for n in assigns if isinstance(n.value, ast.Call)
                 and isinstance(n.value.func, ast.Name) and n.value.func.id == class_name]
        names = {t.id for n in built for t in n.targets if isinstance(t, ast.Name)}
        kept = built + [n for n in assigns if isinstance(n.value, ast.Name) and n.value.id in names]
        if any(_on_app_state(t) for n in kept for t in n.targets):
            return True
    return False
