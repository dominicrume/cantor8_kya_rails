#!/usr/bin/env python3
"""The package says it runs on Python 3.8. Two spellings only work there inside annotations.

    tuple[str, str]   PEP 585, a runtime error before 3.9
    int | None        PEP 604, a runtime error before 3.10

Under `from __future__ import annotations` an ANNOTATION is never evaluated, so both are fine
there. As an ordinary assignment, a default, or in a module without that import, Python
evaluates them at import, and 3.8 raises TypeError. Only CI tests 3.8, so on 27 November 2026
a line `Verdict = tuple[str, str]` shipped to main, and the package could not be imported
on the oldest Python it claims.

This reads every module in the package and reports each such use that would run at import.
It has controls: planted bad code must be flagged and good code must not be.

Run: python3 tests/py38_lint.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ROOT, "pkg", "src", "knowyouragenticai_receipts")
BUILTIN_GENERICS = {"tuple", "list", "dict", "set", "frozenset", "type"}
TYPE_NAMES = BUILTIN_GENERICS | {"str", "int", "float", "bool", "bytes"}


def _has_future_annotations(tree):
    return any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
               and any(a.name == "annotations" for a in n.names) for n in tree.body)


def _annotation_slot(parent, node):
    if isinstance(parent, ast.arg):
        return parent.annotation is node
    if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return parent.returns is node
    if isinstance(parent, ast.AnnAssign):
        return parent.annotation is node
    return False


def _inside_annotation(node, parents):
    while node in parents:
        parent = parents[node]
        if _annotation_slot(parent, node):
            return True
        node = parent
    return False


def _is_type_name(node):
    return (isinstance(node, ast.Constant) and node.value is None) or (
        isinstance(node, ast.Name) and node.id in TYPE_NAMES)


def _risk(node):
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and node.value.id in BUILTIN_GENERICS):
        return "%s[...] is evaluated when this line runs" % node.value.id
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        if _is_type_name(node.left) and _is_type_name(node.right):
            return "a `|` between types is evaluated when this line runs"
    return ""


def violations(source):
    """[(line, why)] for each use that Python 3.8 would evaluate at import."""
    tree = ast.parse(source)
    lazy = _has_future_annotations(tree)
    parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    found = []
    for node in ast.walk(tree):
        why = _risk(node)
        if why and not (lazy and _inside_annotation(node, parents)):
            found.append((node.lineno, why))
    return found


FUTURE = "from __future__ import annotations\n"
CONTROLS = (
    ("a runtime alias is flagged", FUTURE + "V = tuple[str, str]\n", True),
    ("a runtime union is flagged", FUTURE + "U = int | None\n", True),
    ("an annotation under the future import is fine", FUTURE + "def f(x: tuple[int, int]) -> int | None:\n    return None\n", False),
    ("a variable annotation under the future import is fine", FUTURE + "x: dict[str, int] = {}\n", False),
    ("the same annotation WITHOUT the future import is flagged", "def f(x: tuple[int, int]):\n    return x\n", True),
    ("typing.Tuple is fine", "from typing import Tuple\nV = Tuple[str, str]\n", False),
    ("a bit-or of numbers is not a type union", "FLAGS = 1 | 2\n", False),
)


def run_controls():
    bad = [label for label, code, expect in CONTROLS if bool(violations(code)) != expect]
    for label in bad:
        print("  FAIL CONTROL: " + label)
    return not bad


def main():
    if not run_controls():
        print("the controls failed, so a clean report would mean nothing")
        return 1
    print("controls: planted bad code is flagged and good code is not")
    problems = []
    for name in sorted(os.listdir(PACKAGE)):
        if name.endswith(".py"):
            with open(os.path.join(PACKAGE, name), encoding="utf-8") as f:
                problems += ["%s:%d %s" % (name, line, why) for line, why in violations(f.read())]
    if problems:
        print("PYTHON 3.8 WOULD FAIL TO IMPORT THE PACKAGE:")
        for p in problems:
            print("  -", p)
        return 1
    print("PASS no module in the package evaluates a 3.9+ or 3.10+ type spelling at import")
    return 0


if __name__ == "__main__":
    sys.exit(main())
