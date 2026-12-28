"""Token groups for the supported JS/TS and JVM patterns, not a full compiler."""
import re
from typing import NamedTuple


class Token(NamedTuple):
    text: str
    line: int
    children: tuple = ()


# Consume strings and comments as units before looking for API calls.
LEX = re.compile(r'''
    \s+ | //[^\n]* | /\*.*?(?:\*/|\Z)
    | """.*?"""
    | "(?:\\.|[^"\\])*" | '(?:\\.|[^'\\])*' | `(?:\\.|[^`\\])*`
    | [\w$]+ | \.\.\. | => | && | \|\| | .
''', re.VERBOSE | re.DOTALL)
REGEX = re.compile(r"/(?:\\[^\n]|\[(?:\\.|[^\]\\\n])*\]|[^/\\[\n])+/[a-z]*")
OPEN = {"(": ")", "{": "}", "[": "]"}
REGEX_AFTER = {"=", ":", ",", "!", "?", "=>", "return", ";", "&&", "||"}


def groups(source, javascript=False):
    stack, current = [], []
    pos, line = 0, 1
    while pos < len(source):
        match = LEX.match(source, pos)
        text = match[0]
        if javascript and text == "/" and (not current or current[-1].text in REGEX_AFTER):
            regex = REGEX.match(source, pos)
            if regex:
                match, text = regex, regex[0]
        start = line
        line += text.count("\n")
        pos = match.end()
        if text.isspace() or text.startswith(("//", "/*")):
            continue
        if text in OPEN:
            stack.append((current, text, start))
            current = []
        elif text in OPEN.values():
            if not stack or OPEN[stack[-1][1]] != text:
                raise SyntaxError("Unbalanced closing delimiter")
            parent, opener, begin = stack.pop()
            parent.append(Token(opener, begin, tuple(current)))
            current = parent
        else:
            current.append(Token(text, start))
    if stack:
        raise SyntaxError("Unclosed delimiter")
    return tuple(current)


def arguments(tokens):
    """Split only top-level commas. Nested arrays, calls and objects stay intact."""
    parts = []
    start = 0
    for i, token in enumerate(tokens):
        if token.text == ",":
            parts.append(tokens[start:i])
            start = i + 1
    if start < len(tokens):
        parts.append(tokens[start:])
    return parts


def string(tokens):
    if len(tokens) == 1:
        text = tokens[0].text
        if len(text) >= 2 and text[0] in "\"'`" and text[-1] == text[0]:
            return text[1:-1]
    return None


def fetch_method(args):
    if len(args) == 1:
        return "GET"
    if len(args[1]) != 1 or args[1][0].text != "{":
        return None
    method = "GET"
    for prop in arguments(args[1][0].children):
        if not prop:
            continue
        key = string(prop[:1]) or prop[0].text
        # A later explicit method overrides a spread, but the reverse is unknown.
        if key in {"...", "["}:
            method = None
        elif key == "method":
            method = string(prop[2:]) if len(prop) > 2 and prop[1].text == ":" else None
    return method


def skip_type_arguments(tokens, start):
    """Recognize a bounded TypeScript generic before an Axios call."""
    if start >= len(tokens) or tokens[start].text != "<":
        return start
    depth = 0
    for j in range(start, min(start + 64, len(tokens))):
        text = tokens[j].text
        if text == "<":
            depth += 1
        elif text == ">":
            depth -= 1
            if depth == 0:
                return j + 1
        elif text in {";", "=", "&&", "||"}:
            break
    return start


def javascript_calls(source):
    pending = [groups(source, javascript=True)]
    while pending:
        tokens = pending.pop()
        for i, token in enumerate(tokens):
            if token.children:
                pending.append(token.children)
            owner = token.text
            if i and tokens[i - 1].text == ".":
                if owner != "fetch" or i < 2 or tokens[i - 2].text not in {"window", "globalThis"}:
                    continue
            if owner == "fetch":
                j = i + 1
            elif owner in {"app", "router", "axios"} and i + 2 < len(tokens) and tokens[i + 1].text == ".":
                verb = tokens[i + 2].text.upper()
                if verb not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
                    continue
                j = i + 3
                if owner == "axios":
                    j = skip_type_arguments(tokens, j)
            else:
                continue
            if j >= len(tokens) or tokens[j].text != "(":
                continue
            args = arguments(tokens[j].children)
            # Express app.get(name) with no handler reads an application setting.
            if owner in {"app", "router"} and len(args) < 2:
                continue
            path = string(args[0]) if args else None
            if not path:
                continue
            if owner == "fetch":
                verb = fetch_method(args)
            if verb:
                kind = "request" if owner in {"fetch", "axios"} else "route"
                yield kind, verb, path, token.line


MAPPINGS = {verb + "Mapping": verb.upper() for verb in ("Get", "Post", "Put", "Patch", "Delete")}


def mapping_args(tokens):
    paths, method = [""], None
    for n, part in enumerate(arguments(tokens)):
        if len(part) >= 3 and part[1].text == "=":
            name, value = part[0].text, part[2:]
        elif n == 0:
            name, value = "path", part
        else:
            continue
        if name in {"value", "path"}:
            if len(value) == 1 and value[0].text in {"{", "["}:
                paths = [string(entry) for entry in arguments(value[0].children)]
            else:
                paths = [string(value)]
        elif name == "method" and value:
            method = value[-1].text
    return [p for p in paths if p is not None and "$" not in p], method


def spring_routes(source):
    # A class-level RequestMapping applies to its body, never to the next class.
    def scan(tokens, prefixes, top):
        pending = None
        in_class = False
        for i, token in enumerate(tokens):
            if token.text in {"class", "interface", "object"}:
                in_class = True
            elif token.text == "{" and in_class:
                yield from scan(token.children, pending if pending is not None else [""], False)
                pending, in_class = None, False
            elif token.text == "@" and i + 1 < len(tokens):
                name = tokens[i + 1].text
                if name not in MAPPINGS and name != "RequestMapping":
                    continue
                args = tokens[i + 2] if i + 2 < len(tokens) else None
                paths, method = mapping_args(args.children if args and args.text == "(" else ())
                if name == "RequestMapping" and top and not method:
                    pending = paths
                    continue
                verb = MAPPINGS.get(name, method)
                if verb:
                    for prefix in pending if pending is not None else prefixes:
                        for path in paths:
                            yield verb, prefix, path, token.line

    yield from scan(groups(source), [""], True)


def environment_reads(source, javascript):
    """Find literal reads, excluding assignments. No lookup of runtime values."""
    pending = [groups(source, javascript=javascript)]
    while pending:
        tokens = pending.pop()
        for i, token in enumerate(tokens):
            if token.children:
                pending.append(token.children)
            if i and tokens[i - 1].text == ".":
                continue
            if javascript and token.text in {"process", "import"}:
                prefix = ("process", ".", "env") if token.text == "process" else (
                    "import", ".", "meta", ".", "env")
                j = i + len(prefix)
                if j >= len(tokens) or tuple(t.text for t in tokens[i:j]) != prefix:
                    continue
                if tokens[j].text == "[":
                    key = string(tokens[j].children)
                    j += 1
                elif tokens[j].text == "." and j + 1 < len(tokens):
                    key = tokens[j + 1].text
                    j += 2
                else:
                    continue
                if j < len(tokens) and tokens[j].text == "=" and (
                        j + 1 == len(tokens) or tokens[j + 1].text != "="):
                    continue
                if i and tokens[i - 1].text == "delete":
                    continue
            elif not javascript and token.text == "System":
                if [t.text for t in tokens[i + 1:i + 4]] != [".", "getenv", "("]:
                    continue
                key = string(tokens[i + 3].children)
            else:
                continue
            if key:
                yield key, token.line
