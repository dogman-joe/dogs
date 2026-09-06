"""Tiny DTS parser — only what we need for the milestone-1 resolver.

Consumes the textual output of `dtc -I dtb -O dts`, which is regular:
    /dts-v1/;
    / {
        prop = <0x1 0x2>;
        prop2 = "foo\0bar";
        child@addr { ... };
    };

Not a full DTS parser. No preprocessor, no /include/, no &labels — dtc emits
numeric phandles for cross-references, which is all we need.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Node:
    name: str
    parent: "Node | None" = None
    props: dict = field(default_factory=dict)     # name -> list of values
    children: dict = field(default_factory=dict)  # name -> Node

    @property
    def path(self) -> str:
        if self.parent is None:
            return "/"
        pp = self.parent.path
        return (pp.rstrip("/") + "/" + self.name) if pp != "/" else "/" + self.name

    def find(self, path: str) -> "Node | None":
        if path in ("", "/"):
            return self._root()
        node = self._root()
        for p in [p for p in path.strip("/").split("/") if p]:
            node = node.children.get(p)
            if node is None:
                return None
        return node

    def _root(self) -> "Node":
        n = self
        while n.parent is not None:
            n = n.parent
        return n

    def walk(self):
        yield self
        for c in self.children.values():
            yield from c.walk()


# --- tokenizer ---------------------------------------------------------------

_TOK_RE = re.compile(
    r"""
      /\*.*?\*/                          # block comment
    | //[^\n]*                           # line comment
    | \s+                                # whitespace
    | "([^"\\]*(?:\\.[^"\\]*)*)"         # string literal   (g1)
    | (0x[0-9a-fA-F]+|\d+)               # number           (g2)
    | (\[[^\]]*\])                       # byte array       (g3)
    | ([{};=<>,])                        # punctuation      (g4)
    | (/[a-zA-Z0-9_-]+/)                 # directive        (g5)
    | ([A-Za-z_#][A-Za-z0-9_,.+?#@:-]*)  # identifier       (g6)
    """,
    re.VERBOSE | re.DOTALL,
)


def _decode_str(s: str) -> str:
    # dtc uses \0 to separate concatenated strings inside one literal;
    # we keep the NULs so callers can split.
    out = []
    i = 0
    esc_map = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "\"": "\"", "0": "\0"}
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            out.append(esc_map.get(s[i+1], s[i+1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _tokenize(text: str):
    pos = 0
    n = len(text)
    while pos < n:
        m = _TOK_RE.match(text, pos)
        if not m:
            raise SyntaxError(f"unexpected input at offset {pos}: {text[pos:pos+20]!r}")
        pos = m.end()
        s, num, ba, punct, direc, ident = (
            m.group(1), m.group(2), m.group(3), m.group(4), m.group(5), m.group(6),
        )
        if s is not None:
            yield ("STR", _decode_str(s))
        elif num is not None:
            yield ("NUM", int(num, 0))
        elif ba is not None:
            yield ("BYTES", bytes(int(h, 16) for h in ba[1:-1].split()))
        elif punct is not None:
            yield (punct, punct)
        elif direc is not None:
            yield ("DIRECTIVE", direc)
        elif ident is not None:
            yield ("ID", ident)
        # whitespace / comments: drop
    yield ("EOF", None)


# --- parser ------------------------------------------------------------------

class _Parser:
    def __init__(self, text: str):
        # dtc writes the root as a bare '/'. Rewrite to an identifier so the
        # tokenizer + parser can handle it uniformly.
        text = re.sub(r"^\s*/\s*\{", "__ROOT__ {", text, count=1, flags=re.M)
        self.toks = list(_tokenize(text))
        self.i = 0

    def _peek(self):
        return self.toks[self.i]

    def _eat(self, kind=None):
        t = self.toks[self.i]
        if kind is not None and t[0] != kind:
            raise SyntaxError(f"expected {kind}, got {t} (tok #{self.i})")
        self.i += 1
        return t

    def parse(self) -> Node:
        # Leading directives (/dts-v1/;  /memreserve/ 0 0;)
        while self._peek()[0] == "DIRECTIVE":
            self._eat()
            while self._peek()[0] != ";":
                self._eat()
            self._eat(";")

        root_tok = self._eat("ID")
        if root_tok[1] != "__ROOT__":
            raise SyntaxError(f"expected root '/', got {root_tok}")
        self._eat("{")
        root = Node(name="")
        self._body(root)
        self._eat(";")
        self._eat("EOF")
        return root

    def _body(self, node: Node):
        while True:
            t = self._peek()
            if t[0] == "}":
                self._eat("}")
                return
            if t[0] != "ID":
                raise SyntaxError(f"expected ID or '}}', got {t}")
            name = self._eat("ID")[1]
            nxt = self._peek()
            if nxt[0] == "{":
                self._eat("{")
                child = Node(name=name, parent=node)
                self._body(child)
                self._eat(";")
                node.children[name] = child
            elif nxt[0] == "=":
                self._eat("=")
                node.props[name] = self._value_list()
                self._eat(";")
            elif nxt[0] == ";":
                self._eat(";")
                node.props[name] = []   # boolean prop
            else:
                raise SyntaxError(f"unexpected {nxt} after property {name!r}")

    def _value_list(self):
        vals = [self._value()]
        while self._peek()[0] == ",":
            self._eat(",")
            vals.append(self._value())
        return vals

    def _value(self):
        t = self._peek()
        if t[0] == "STR":
            return self._eat("STR")[1]
        if t[0] == "BYTES":
            return self._eat("BYTES")[1]
        if t[0] == "<":
            self._eat("<")
            cells = []
            while self._peek()[0] != ">":
                if self._peek()[0] != "NUM":
                    raise SyntaxError(f"expected NUM in cell array, got {self._peek()}")
                cells.append(self._eat("NUM")[1])
            self._eat(">")
            return cells
        raise SyntaxError(f"unexpected value token {t}")


def parse_dts(text: str) -> Node:
    return _Parser(text).parse()


# --- helpers -----------------------------------------------------------------

def prop_cells(node: Node, name: str) -> list[int] | None:
    v = node.props.get(name)
    if not v:
        return None
    if len(v) == 1 and isinstance(v[0], list):
        return v[0]
    flat = []
    for x in v:
        if isinstance(x, list):
            flat.extend(x)
        else:
            return None
    return flat


def prop_strings(node: Node, name: str) -> list[str] | None:
    v = node.props.get(name)
    if not v:
        return None
    out = []
    for x in v:
        if not isinstance(x, str):
            return None
        out.extend(s for s in x.split("\0") if s)
    return out


def prop_string(node: Node, name: str) -> str | None:
    ss = prop_strings(node, name)
    return ss[0] if ss else None


def address_size_cells(node: Node) -> tuple[int, int]:
    p = node.parent
    ac, sc = 2, 1
    if p is not None:
        v = prop_cells(p, "#address-cells")
        if v: ac = v[0]
        v = prop_cells(p, "#size-cells")
        if v: sc = v[0]
    return ac, sc


def reg_base_size(node: Node) -> tuple[int, int]:
    ac, sc = address_size_cells(node)
    cells = prop_cells(node, "reg")
    if cells is None:
        raise ValueError(f"node {node.path} has no reg")
    if len(cells) < ac + sc:
        raise ValueError(f"node {node.path} reg needs {ac+sc} cells, has {len(cells)}")
    def combine(vals):
        v = 0
        for c in vals:
            v = (v << 32) | (c & 0xFFFFFFFF)
        return v
    return combine(cells[:ac]), combine(cells[ac:ac+sc])


def find_by_phandle(root: Node, phandle: int) -> Node | None:
    for n in root.walk():
        for pn in ("phandle", "linux,phandle"):
            v = prop_cells(n, pn)
            if v and v[0] == phandle:
                return n
    return None
