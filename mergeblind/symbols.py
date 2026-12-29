"""Static Python call binding. Never import the target or evaluate default values."""
import ast
from collections import Counter
from inspect import Parameter as Param, Signature
from typing import NamedTuple


class Fact(NamedTuple):
    kind: str
    key: str
    line: int
    detail: object = ""


class Call(NamedTuple):
    positional: int
    keywords: tuple

    def binds(self, signature):
        try:
            signature.bind(*([None] * self.positional), **dict.fromkeys(self.keywords))
        except TypeError:
            return False
        return True


def signature(args):
    """Reconstruct only the parameter kinds, names and presence of defaults."""
    params = []
    positional = args.posonlyargs + args.args
    required = len(positional) - len(args.defaults)
    for i, arg in enumerate(positional):
        kind = Param.POSITIONAL_ONLY if i < len(args.posonlyargs) else Param.POSITIONAL_OR_KEYWORD
        params.append(Param(arg.arg, kind, default=Param.empty if i < required else ...))
    if args.vararg:
        params.append(Param(args.vararg.arg, Param.VAR_POSITIONAL))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        params.append(Param(arg.arg, Param.KEYWORD_ONLY,
                            default=Param.empty if default is None else ...))
    if args.kwarg:
        params.append(Param(args.kwarg.arg, Param.VAR_KEYWORD))
    return Signature(params)


def qualified_imports(node, package):
    if isinstance(node, ast.Import):
        for item in node.names:
            root = item.name.split(".")[0]
            yield item.asname or root, item.name if item.asname else root
    if isinstance(node, ast.ImportFrom):
        parts = []
        if node.level:
            if node.level > len(package):
                return
            parts = package[:len(package) - node.level + 1]
        if node.module:
            parts = parts + [node.module]
        for item in node.names:
            if item.name != "*":
                yield item.asname or item.name, ".".join([*parts, item.name])


def dotted(node, names):
    suffix = []
    while isinstance(node, ast.Attribute):
        suffix.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name) and node.id in names:
        return ".".join([names[node.id], *reversed(suffix)])
    return ""


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


class LocalBindings(ast.NodeVisitor):
    """Count writes in a single lexical scope, excluding nested bodies."""

    def __init__(self):
        self.counts = Counter()

    def visit_arg(self, node):
        self.counts[node.arg] += 1

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.counts[node.id] += 1

    def visit_alias(self, node):
        self.counts[node.asname or node.name.split(".")[0]] += 1

    def visit_FunctionDef(self, node):
        self.counts[node.name] += 1

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        pass


class Uses(ast.NodeVisitor):
    def __init__(self, names, package):
        self.names = names
        self.package = package
        self.facts = []

    def visit_function(self, node):
        statements = node.body if isinstance(node.body, list) else [node.body]
        local = LocalBindings()
        local.visit(node.args)
        for statement in statements:
            local.visit(statement)
        outer = self.names
        self.names = {k: v for k, v in outer.items() if k not in local.counts}
        for statement in statements:
            # Only direct, unconditional imports with no other local writes.
            for name, target in qualified_imports(statement, self.package):
                if local.counts[name] == 1:
                    self.names[name] = target
            self.visit(statement)
        self.names = outer

    visit_FunctionDef = visit_AsyncFunctionDef = visit_Lambda = visit_function

    def visit_Call(self, node):
        name = dotted(node.func, self.names)
        if name in {"os.getenv", "os.environ.get"}:
            if len(node.args) == 1 and not node.keywords:
                self.env(node.args[0], node.lineno)
        elif (name and not any(isinstance(a, ast.Starred) for a in node.args)
              and all(k.arg is not None for k in node.keywords)):
            call = Call(len(node.args), tuple(sorted(k.arg for k in node.keywords)))
            self.facts.append(Fact("call", name, node.lineno, call))
        self.generic_visit(node)

    def visit_Subscript(self, node):
        if isinstance(node.ctx, ast.Load) and dotted(node.value, self.names) == "os.environ":
            self.env(node.slice, node.lineno)
        self.generic_visit(node)

    def env(self, key, line):
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            self.facts.append(Fact("env-read", key.value, line))


def python_symbols(path, module):
    parts = list(path.with_suffix("").parts)
    if len(parts) > 1 and parts[0] == "src":
        parts.pop(0)
    package = parts[:-1]
    if parts[-1] == "__init__":
        parts.pop()
    # Type-checking overloads precede one runtime implementation.
    imports = {name: target for node in module.body
               for name, target in qualified_imports(node, package)}
    implementations = {node.name for node in module.body
                       if isinstance(node, FUNCTIONS) and not node.decorator_list}
    names, counts = {}, Counter()
    bindings = []
    for node in module.body:
        for name, target in qualified_imports(node, package):
            names[name] = target
            counts[name] += 1
            bindings.append((name, node))
        if (isinstance(node, FUNCTIONS) and node.name in implementations
                and len(node.decorator_list) == 1 and dotted(node.decorator_list[0], imports)
                in {"typing.overload", "typing_extensions.overload"}):
            continue
        if isinstance(node, FUNCTIONS + (ast.ClassDef,)):
            names[node.name] = ".".join([*parts, node.name])
            counts[node.name] += 1
            bindings.append((node.name, node))
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name):
                    counts[target.id] += 1
                    bindings.append((target.id, node))
    for name, node in bindings:
        key = ".".join([*parts, name])
        if isinstance(node, FUNCTIONS) and not node.decorator_list and counts[name] == 1:
            yield Fact("function", key, node.lineno, signature(node.args))
        else:
            # An imported alias or a wrapped callable may still be available.
            yield Fact("binding", key, node.lineno)
    uses = Uses({k: v for k, v in names.items() if counts[k] == 1}, package)
    uses.visit(module)
    yield from uses.facts
