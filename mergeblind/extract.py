"""Small, deliberately conservative contract extractors. Never import project code."""
import ast
import re
from pathlib import PurePosixPath

from . import javascript
from .symbols import Fact, python_symbols
from .repo import ENV_TEMPLATES
from .syntax import environment_reads, groups, javascript_calls, spring_routes


ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
DECLARATION = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=")
VERBS = {"GET", "POST", "PATCH", "PUT", "DELETE", "HEAD", "OPTIONS"}
VERSION = re.compile(r"V(\d+(?:[._]\d+)*)__.+\.sql$")
PARAM = re.compile(r"^(?:\$\{[^{}]+\}|\{[\w-]+\}|:[\w-]+)$")


def endpoint(method, path):
    if not path.startswith("/") or path.startswith("//"):
        return None
    route = re.split(r"[?#]", path, maxsplit=1)[0]
    route = "/".join("{}" if PARAM.fullmatch(x) else x for x in route.split("/"))
    if "$" in route or " " in route:
        return None
    return method.upper() + " " + route


def join(prefix, route):
    return (prefix or "/") if not route else prefix.rstrip("/") + "/" + route.lstrip("/")


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def python_facts(path, source):
    module = ast.parse(source)
    yield from python_symbols(path, module)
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
            if verb not in VERBS:
                continue
            prefix = prefixes.get(getattr(deco.func.value, "id", ""), "")
            route = (literal(deco.args[0]) if deco.args else
                     next((literal(k.value) for k in deco.keywords if k.arg == "path"), None))
            if prefix is not None and route is not None:
                key = endpoint(verb, join(prefix, route))
                if key:
                    yield Fact("route", key, deco.lineno)


def extract(filename, source):
    path = PurePosixPath(filename)
    match = VERSION.fullmatch(path.name)
    if path.name in ENV_TEMPLATES:
        for line, text in enumerate(source.splitlines(), 1):
            declaration = DECLARATION.match(text)
            if declaration:
                yield Fact("env-key", declaration[1], line)
    elif match:
        parts = [str(int(n)) for n in re.split("[._]", match[1])]
        while len(parts) > 1 and parts[-1] == "0":
            parts.pop()
        yield Fact("flyway", f"{path.parent} / V{'.'.join(parts)}", 1, path.name)
    elif path.suffix == ".py":
        yield from python_facts(path, source)
    elif path.suffix in {".java", ".kt"}:
        if "getenv" in source:
            yield from env_facts(groups(source), False)
        for verb, prefix, route, line in spring_routes(source):
            key = endpoint(verb, join(prefix, route))
            if key:
                yield Fact("route", key, line)
    elif path.suffix in javascript.EXTENSIONS:
        tokens = groups(source, javascript=True)
        yield from javascript.symbols(path, tokens)
        if "env" in source:
            yield from env_facts(tokens, True)
        for kind, verb, route, line in sorted(javascript_calls(tokens), key=lambda c: c[3]):
            key = endpoint(verb, route)
            if key:
                yield Fact(kind, key, line)


def env_facts(tokens, js):
    for key, line in environment_reads(tokens, js):
        if ENV_NAME.fullmatch(key):
            yield Fact("env-read", key, line)
