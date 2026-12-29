"""How check_store_wiring.py decides that a store class is wired."""
from __future__ import annotations

import ast
import re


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
