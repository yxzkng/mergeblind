"""Static local module contracts. The scanner never loads a JS runtime or a tsconfig."""
import posixpath
import re
from collections import defaultdict
from typing import NamedTuple

from .symbols import Fact
from .syntax import Token, arguments, skip_type_arguments, string

TYPESCRIPT = (".ts", ".tsx", ".mts", ".cts")
EXTENSIONS = TYPESCRIPT + (".js", ".jsx", ".mjs", ".cjs")
IDENT = re.compile(r"(?:[^\W\d]|\$)[\w$]*")
EMPTY = Token("", 0)


class Signature(NamedTuple):
    minimum: int
    maximum: int
    typed: bool

    def __str__(self):
        upper = "…" if self.maximum < 0 else self.maximum
        bounds = str(upper) if self.minimum == upper else f"{self.minimum}–{upper}"
        return f"({bounds} positional)"


class Call(NamedTuple):
    count: int
    typed: bool

    def binds(self, signature):
        if self.count < signature.minimum:
            return False
        # Extra arguments are normal in JS. Only enforce a TS upper bound.
        return (not self.typed or not signature.typed or signature.maximum < 0
                or self.count <= signature.maximum)


def at(tokens, i):
    return tokens[i] if 0 <= i < len(tokens) else EMPTY


def parts(tokens):
    """Split parameters and calls, retaining commas in generic types."""
    start = i = 0
    while i < len(tokens):
        if tokens[i].text == "<":
            end = skip_type_arguments(tokens, i)
            if end > i:
                i = end
                continue
        if tokens[i].text == ",":
            yield tokens[start:i]
            start = i + 1
        i += 1
    if start < len(tokens):
        yield tokens[start:]


def signature(params, typed):
    low = high = 0
    for param in parts(params):
        if not param:
            return None
        if typed and param[0].text == "this":
            continue
        if param[0].text == "...":
            # Tuple rest parameters can impose additional bounds.
            if typed and any(t.text == "[" and t.children for t in param):
                return None
            return Signature(low, -1, typed)
        high += 1
        if at(param, 1).text != "?" and not any(t.text == "=" for t in param):
            low = high
    return Signature(low, high, typed)


def function_at(tokens, start, typed):
    """Read a declaration, function expression or arrow. Ignore default values."""
    i = start + int(at(tokens, start).text == "async" and at(tokens, start + 1).text != "=>")
    declaration = at(tokens, i).text == "function"
    if declaration:
        i += 1
        if at(tokens, i).text == "*":
            i += 1
        if IDENT.fullmatch(at(tokens, i).text):
            i += 1
    i = skip_type_arguments(tokens, i)
    param = at(tokens, i)
    if param.text != "(":
        if not declaration and IDENT.fullmatch(param.text) and at(tokens, i + 1).text == "=>":
            return Signature(1, 1, typed)
        return None
    end = i + 1
    if at(tokens, end).text == ":":
        # Return annotation between a parameter list and a body.
        end += 1
        if at(tokens, end).text == "{":
            end += 1
        while end < min(i + 96, len(tokens)) and tokens[end].text not in {
                "{", "=>", ";", "export", "function", "const", "let", "var", "="}:
            end += 1
    if at(tokens, end).text != ("{" if declaration else "=>"):
        return None
    return signature(param.children, typed)


def entries(group, alias="as"):
    for part in arguments(group.children):
        if len(part) == 1:
            yield part[0].text, part[0].text
        elif len(part) == 3 and part[1].text == alias:
            yield part[0].text, part[2].text


def target(path, spec):
    if not spec or not spec.startswith(("./", "../")) or any(c in spec for c in "\\?#\0"):
        return None
    name = posixpath.normpath(posixpath.join(str(path.parent), spec))
    if name == ".." or name.startswith("../"):
        return None
    return name


def imports(path, tokens):
    """Yield (local name, module path, exported name). A star denotes a namespace."""
    for i, token in enumerate(tokens):
        if token.text == "import":
            j = i + 1
            names = []
            if at(tokens, j).text == "type":
                continue
            if IDENT.fullmatch(at(tokens, j).text):
                names.append(("default", tokens[j].text))
                j += 1
                if at(tokens, j).text == ",":
                    j += 1
            if at(tokens, j).text == "{":
                names.extend(entries(tokens[j]))
                j += 1
            elif at(tokens, j).text == "*" and at(tokens, j + 1).text == "as":
                names.append(("*", at(tokens, j + 2).text))
                j += 3
            if at(tokens, j).text != "from":
                continue
            module = target(path, string(tokens[j + 1:j + 2]))
        elif token.text in {"const", "let", "var"}:
            binding, eq, require, args = (at(tokens, j) for j in range(i + 1, i + 5))
            if (eq.text, require.text, args.text) != ("=", "require", "("):
                continue
            module = target(path, string(args.children))
            if binding.text == "{":
                names = entries(binding, ":")
            elif at(tokens, i + 5).text == ".":
                names = [(at(tokens, i + 6).text, binding.text)]
            else:
                names = [("require", binding.text)]
        else:
            continue
        if module:
            for name, local in names:
                yield local, module, name


def exports(path, tokens, typed):
    """Publish only exported functions. Opaque bindings prevent false deletions."""
    definitions = defaultdict(list)
    public = []
    for i, token in enumerate(tokens):
        kind = token.text
        prev = at(tokens, i - 1).text
        if kind == "function":
            j = i + 1 + int(at(tokens, i + 1).text == "*")
            name = at(tokens, j).text
            if IDENT.fullmatch(name):
                definitions[name].append((token.line, function_at(tokens, i, typed)))
                if prev == "export" or (prev == "async" and at(tokens, i - 2).text == "export"):
                    public.append((name, name, token.line, None))
        elif kind in {"const", "let", "var", "class"}:
            name = at(tokens, i + 1).text
            if not IDENT.fullmatch(name):
                continue
            value = None
            if kind == "const" and at(tokens, i + 2).text == "=":
                value = function_at(tokens, i + 3, typed)
            definitions[name].append((token.line, value))
            if prev == "export":
                public.append((name, name, token.line, None))
        elif kind == "export":
            item = at(tokens, i + 1)
            if item.text == "{":
                remote = at(tokens, i + 2).text == "from"
                for local, name in entries(item):
                    public.append((name, None if remote else local, token.line, None))
            elif item.text == "*":
                public.append(("*", None, token.line, None))
            elif item.text == "default":
                value = function_at(tokens, i + 2, typed)
                public.append(("default", at(tokens, i + 2).text, token.line, value))
            elif item.text == "declare":
                public.append((at(tokens, i + 3).text, None, token.line, None))
        elif kind == "exports" and (prev != "." or at(tokens, i - 2).text == "module"):
            j = i + 1
            name = "default"
            if at(tokens, j).text == ".":
                name = at(tokens, j + 1).text
                j += 2
            if at(tokens, j).text != "=":
                continue
            rhs = at(tokens, j + 1)
            if name == "default" and rhs.text == "{":
                for prop in arguments(rhs.children):
                    if not prop:
                        continue
                    key = prop[0].text
                    if key == "...":
                        public.append(("*", None, token.line, None))
                    elif len(prop) == 1:
                        public.append((key, key, prop[0].line, None))
                    elif at(prop, 1).text == ":":
                        public.append((key, at(prop, 2).text, prop[0].line, function_at(prop, 2, typed)))
                    else:
                        value = (signature(prop[1].children, typed)
                                 if prop[1].text == "(" and at(prop, 2).text == "{" else None)
                        public.append((key, None, prop[0].line, value))
            else:
                public.append((name, rhs.text, token.line, function_at(tokens, j + 1, typed)))
                if name == "default":
                    # Assigning a module wholesale may also forward named exports.
                    public.append(("*", None, token.line, None))

    for name, local, line, value in public:
        matches = definitions.get(local, ())
        if value is None and len(matches) == 1:
            line, value = matches[0]
        yield Fact("function" if value else "binding", f"{path}#{name}", line, value or "")


def shadowed(tokens, names):
    """Hide imported names redeclared within this block."""
    hidden = set()
    for i, token in enumerate(tokens):
        if token.text in {"function", "class", "const", "let", "var"}:
            item = at(tokens, i + 1)
            hidden.add(item.text)
            if item.text in {"{", "["}:
                hidden.update(t.text for t in item.children)
    return names.keys() & hidden


def parameter_names(tokens, body):
    """Look past short TypeScript return annotations to find shadowing parameters."""
    j = body - 1
    if at(tokens, j).text != "(":
        if at(tokens, body).text == "=>" and at(tokens, body - 2).text != ":":
            return {at(tokens, j).text}
        while j > max(0, body - 64) and tokens[j].text not in {":", ";", "=", "{", "=>", ","}:
            j -= 1
        if at(tokens, j).text != ":" or at(tokens, j - 1).text != "(":
            return set()
        j -= 1
    if at(tokens, j - 1).text in {"if", "switch", "while", "for"}:
        return set()
    names = set()
    for part in parts(tokens[j].children):
        binding = at(part, int(at(part, 0).text == "..."))
        names.add(binding.text)
        if binding.text in {"{", "["}:
            names.update(t.text for t in binding.children)
    return names


def calls(tokens, names, typed, top=True):
    if not top:
        hidden = shadowed(tokens, names)
        if hidden:
            names = {k: v for k, v in names.items() if k not in hidden}
    if not names:
        return
    # Parameter shadowing applies to a body, including a concise arrow expression.
    outer = names
    for i, token in enumerate(tokens):
        prev = at(tokens, i - 1)
        if token.text in {";", ","}:
            names = outer
        if token.text == "=>":
            hidden = parameter_names(tokens, i)
            names = {k: v for k, v in names.items() if k not in hidden}
        if token.children:
            nested = names
            if token.text == "{" and prev.text != "=>":
                hidden = parameter_names(tokens, i)
                if hidden:
                    nested = {k: v for k, v in names.items() if k not in hidden}
            yield from calls(token.children, nested, typed, False)
            if token.text == "{" and prev.text == "=>":
                names = outer
        if token.text not in names or prev.text in {".", "function", "new", "class", "@"}:
            continue
        module, name = names[token.text]
        j = i + 1
        if name in {"*", "require"} and at(tokens, j).text == ".":
            name = at(tokens, j + 1).text
            j += 2
        elif name == "*":
            continue
        elif name == "require":
            name = "default"
        j = skip_type_arguments(tokens, j)
        args = at(tokens, j)
        if args.text != "(" or at(tokens, j + 1).text in {"{", "=>"}:
            continue
        actual = list(parts(args.children))
        if any(not part or part[0].text == "..." for part in actual):
            continue
        yield Fact("call", f"{module}#{name}", token.line, Call(len(actual), typed))


def symbols(path, tokens):
    if str(path).endswith((".d.ts", ".d.mts", ".d.cts")):
        return
    typed = path.suffix in TYPESCRIPT
    yield from exports(path, tokens, typed)
    names = {local: (module, name) for local, module, name in imports(path, tokens)}
    if names:
        yield from calls(tokens, names, typed)


def candidates(module):
    """Match repository paths only, including emitted extensions used by TS imports."""
    aliases = {".js": (".js", ".ts", ".tsx", ".jsx"), ".jsx": (".jsx", ".tsx"),
               ".mjs": (".mjs", ".mts"), ".cjs": (".cjs", ".cts")}
    stem, ext = posixpath.splitext(module)
    if ext in EXTENSIONS:
        for suffix in aliases.get(ext, (ext,)):
            yield stem + suffix
    else:
        for suffix in EXTENSIONS:
            yield module + suffix
            yield posixpath.join(module, "index" + suffix)


def resolve_key(key, snapshots, notes=None):
    """Keep a deleted module resolvable from the base. Never guess across collisions."""
    if "#" not in key:
        return key
    module, name = key.rsplit("#", 1)
    paths = [p for p in candidates(module)
             if any(p in getattr(s, "paths", ()) or ("function", f"{p}#{name}") in s
                    for s in snapshots)]
    if len(paths) == 1:
        return f"{paths[0]}#{name}"
    if len(paths) > 1 and notes is not None:
        notes.add(f"Multiple local files match {module}. Verify the import of {name}.")
    return None
