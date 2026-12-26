"""Small, deliberately conservative contract extractors. Never import project code."""
import ast
import re
from pathlib import PurePosixPath
from typing import NamedTuple


class Fact(NamedTuple):
    kind: str
    key: str
    line: int
    detail: str = ""


VERBS = {"GET", "POST", "PATCH", "PUT", "DELETE", "HEAD", "OPTIONS"}
VERSION = re.compile(r"V(\d+(?:[._]\d+)*)__.+\.sql$")
PARAM = re.compile(r"^(?:\$\{[^{}]+\}|\{[\w-]+\}|:[\w-]+)$")
SPRING = re.compile(r'@(Get|Post|Delete|Put|Patch)Mapping\s*\(\s*(?:(?:path|value)\s*=\s*)?"([^"]*)"')
PREFIX = re.compile(r'@RequestMapping\s*\(\s*(?:(?:path|value)\s*=\s*)?"([^"]*)"')
JS = re.compile(
    r"""\b(?P<owner>fetch|(?:axios|app|router)\s*\.\s*(?:get|put|post|delete|patch|head|options))"""
    r"""\s*\(\s*(?P<quote>['"\x60])(?P<path>/[^'"\x60\n]*?)(?P=quote)\s*(?P<end>[,)])"""
)
METHOD = re.compile(r"""(?:['"]?method['"]?)\s*:\s*['"]([a-zA-Z]+)['"]""", re.I)


def endpoint(method, path):
    if not path.startswith("/") or path.startswith("//"):
        return None
    route = re.split(r"[?#]", path, maxsplit=1)[0]
    route = "/".join("{}" if PARAM.fullmatch(x) else x for x in route.split("/"))
    if "$" in route or " " in route:
        return None
    return method.upper() + " " + route


def join(prefix, route):
    return prefix.rstrip("/") + "/" + route.lstrip("/")


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def python_facts(path, source):
    module = ast.parse(source)
    prefixes = {}
    rev = parent = None
    for node in module.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        name = getattr(target, "id", "")
        value = node.value
        if name == "revision":
            rev = literal(value)
        elif name == "down_revision":
            parent = literal(value)
            line = node.lineno
        elif isinstance(value, ast.Call):
            callee = getattr(value.func, "id", getattr(value.func, "attr", None))
            if callee == "APIRouter":
                prefixes[name] = next((literal(k.value) for k in value.keywords
                                       if k.arg == "prefix"), "")
    if rev and parent and path.parent.name == "versions":
        yield Fact("alembic", f"{path.parent} / {parent}", line, rev)
    for node in ast.walk(module):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Attribute):
                continue
            verb = deco.func.attr.upper()
            if verb not in VERBS or not deco.args:
                continue
            prefix = prefixes.get(getattr(deco.func.value, "id", ""), "")
            route = literal(deco.args[0])
            if prefix is not None and route is not None:
                key = endpoint(verb, join(prefix, route))
                if key:
                    yield Fact("route", key, deco.lineno)


def extract(filename, source):
    path = PurePosixPath(filename)
    match = VERSION.fullmatch(path.name)
    if match:
        parts = [str(int(n)) for n in re.split("[._]", match[1])]
        while len(parts) > 1 and parts[-1] == "0":
            parts.pop()
        yield Fact("flyway", f"{path.parent} / V{'.'.join(parts)}", 1, path.name)
    elif path.suffix == ".py":
        yield from python_facts(path, source)
    elif path.suffix in {".java", ".kt"}:
        prefix = ""
        for num, line in enumerate(source.splitlines(), 1):
            if line.lstrip().startswith(("//", "/*", "*")):
                continue
            if found := PREFIX.search(line):
                prefix = found[1]
            for found in SPRING.finditer(line):
                key = endpoint(found[1], join(prefix, found[2]))
                if key:
                    yield Fact("route", key, num)
    elif path.suffix in {".js", ".ts", ".jsx", ".tsx"}:
        for num, line in enumerate(source.splitlines(), 1):
            if line.lstrip().startswith(("//", "/*", "*")):
                continue
            for call in JS.finditer(line):
                who = re.sub(r"\s", "", call["owner"])
                kind = "request"
                if who == "fetch":
                    method = "GET"
                    if call["end"] == ",":
                        options = line[call.end():].strip()
                        found = METHOD.search(options.split("}", 1)[0])
                        if not options.startswith("{") or not found:
                            continue
                        method = found[1].upper()
                else:
                    label, method = who.split(".")
                    if label != "axios":
                        kind = "route"
                key = endpoint(method, call["path"])
                if key:
                    yield Fact(kind, key, num)
