"""Minimal KiCad s-expression reader/writer."""
import re

class Sym(str):
    """Unquoted atom."""

_tok = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))', re.S)

def parse(text):
    stack, cur = [], []
    pos = 0
    n = len(text)
    while pos < n:
        m = _tok.match(text, pos)
        if not m:
            if text[pos:].strip() == "": break
            raise ValueError(f"parse error at {pos}: {text[pos:pos+40]!r}")
        pos = m.end()
        if m.group(1):
            stack.append(cur); cur = []
        elif m.group(2):
            done = cur; cur = stack.pop(); cur.append(done)
        elif m.group(3) is not None:
            cur.append(m.group(3).replace('\\"', '"').replace('\\\\', '\\'))
        else:
            cur.append(Sym(m.group(4)))
    return cur[0] if len(cur) == 1 else cur

def q(s):
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'

def dump(node, ind=0):
    if not isinstance(node, list):
        if isinstance(node, Sym): return str(node)
        if isinstance(node, bool): return "yes" if node else "no"
        if isinstance(node, (int, float)): return fmt(node)
        return q(node)
    if all(not isinstance(x, list) for x in node):
        return "(" + " ".join(dump(x) for x in node) + ")"
    out = "(" + " ".join(dump(x) for x in node if not isinstance(x, list))
    for x in node:
        if isinstance(x, list):
            out += "\n" + "\t" * (ind + 1) + dump(x, ind + 1)
    return out + "\n" + "\t" * ind + ")"

def fmt(v):
    if isinstance(v, int): return str(v)
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s

def find(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]

def first(node, key):
    r = find(node, key)
    return r[0] if r else None
