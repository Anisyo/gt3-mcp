"""GT Designer3 GS1 (screen/project source text) parser + serializer.

Grammar (as written by GTCORE):
    /** header */
    class Name {                      -> Node(kind='class')
        variable Name /* note */ {    -> Node(kind='variable', note='note')
        Key = "v";                    -> Prop
        Key = "part1",                -> Prop with several quoted parts (long values wrapped at 80)
              "part2";
    }
Indentation = one TAB per level. Round-trips byte-exact (see selftest()).
"""
import re

_LINE = re.compile(r'^(\t*)(?:(class|variable)\s+(\w+)(?:\s+"((?:[^"\\]|\\.)*)")?(?:\s*/\*\s*(.*?)\s*\*/)?\s*\{|(\})|(\w+) = (.*))$')
_VAL = re.compile(r'^"((?:[^"\\]|\\.)*)"([,;])(?:\s*/\*\s*(.*?)\s*\*/)?$')
_CMT = re.compile(r'^\t*(/\*.*\*/)\s*$')
WRAP = 80


class Comment:
    """a line that is only /* ... */ (e.g. the RecordHeaders legend in recipe files)"""
    __slots__ = ('text',)

    def __init__(self, text):
        self.text = text

    def __repr__(self):
        return self.text


class Prop:
    __slots__ = ('key', 'parts', 'tail')

    def __init__(self, key, value=None, parts=None, tail=None):
        self.key, self.tail = key, tail
        self.parts = parts if parts is not None else _wrap(value)

    @property
    def value(self):
        return ''.join(self.parts)

    @value.setter
    def value(self, v):
        self.parts = _wrap(v)

    def __repr__(self):
        return f'{self.key}={self.value!r}'


def _wrap(v):
    v = '' if v is None else str(v)
    if len(v) <= WRAP:
        return [v]
    return [v[i:i + WRAP] for i in range(0, len(v), WRAP)]


class Node:
    __slots__ = ('kind', 'name', 'note', 'items', 'arg')

    def __init__(self, kind='class', name='', note=None, items=None, arg=None):
        self.kind, self.name, self.note, self.arg = kind, name, note, arg
        self.items = items if items is not None else []

    # ---- props
    def get(self, key, default=None):
        for it in self.items:
            if isinstance(it, Prop) and it.key == key:
                return it.value
        return default

    def set(self, key, value, after=None):
        """set first prop 'key' (or insert it after prop 'after' / at end of props)"""
        for it in self.items:
            if isinstance(it, Prop) and it.key == key:
                it.value = value
                return it
        p = Prop(key, value)
        idx = None
        if after:
            for i, it in enumerate(self.items):
                if isinstance(it, Prop) and it.key == after:
                    idx = i + 1
        if idx is None:   # after the last prop, before children
            idx = 0
            for i, it in enumerate(self.items):
                if isinstance(it, Prop):
                    idx = i + 1
        self.items.insert(idx, p)
        return p

    def delete(self, key):
        self.items = [it for it in self.items if not (isinstance(it, Prop) and it.key == key)]

    def props(self):
        return [it for it in self.items if isinstance(it, Prop)]

    # ---- children
    def children(self, name=None, kind=None):
        return [it for it in self.items if isinstance(it, Node)
                and (name is None or it.name == name) and (kind is None or it.kind == kind)]

    def walk(self):
        yield self
        for c in self.children():
            yield from c.walk()

    def find(self, name):
        return [n for n in self.walk() if n.name == name]

    def __repr__(self):
        return f'<{self.kind} {self.name} {len(self.items)} items>'


class Doc:
    def __init__(self, header, root, trailer=''):
        self.header, self.root, self.trailer = header, root, trailer


def parse(text):
    if isinstance(text, bytes):
        text = text.decode('latin1')
    lines = text.split('\n')
    i = 0
    header = []
    while i < len(lines) and not _LINE.match(lines[i]):
        header.append(lines[i])
        i += 1
    stack = []
    root = None
    trailer = []
    while i < len(lines):
        ln = lines[i]
        i += 1
        if root is not None and not stack:
            trailer.append(ln)
            continue
        mc = _CMT.match(ln)
        if mc and stack:
            stack[-1].items.append(Comment(mc.group(1)))
            continue
        m = _LINE.match(ln)
        if not m:
            raise ValueError(f'GS1 line {i}: {ln!r}')
        ind, kind, name, arg, note, close, key, rest = m.groups()
        if kind:
            n = Node(kind, name, note, arg=arg)
            if stack:
                stack[-1].items.append(n)
            else:
                root = n
            stack.append(n)
        elif close:
            stack.pop()
        else:
            parts, tail = [], None
            while True:
                m2 = _VAL.match(rest.strip())
                if not m2:
                    raise ValueError(f'GS1 line {i}: bad value {rest!r}')
                parts.append(m2.group(1))
                if m2.group(2) == ';':
                    tail = m2.group(3)
                    break
                rest = lines[i]
                i += 1
            stack[-1].items.append(Prop(key, parts=parts, tail=tail))
    return Doc('\n'.join(header), root, '\n'.join(trailer))


def dump(doc):
    out = [doc.header] if doc.header else []

    def emit(n, d):
        t = '\t' * d
        note = f' /* {n.note} */' if n.note is not None else ''
        arg = f' "{n.arg}"' if n.arg is not None else ''
        out.append(f'{t}{n.kind} {n.name}{arg}{note} {{')
        for it in n.items:
            if isinstance(it, Node):
                emit(it, d + 1)
            elif isinstance(it, Comment):
                out.append(f'{t}\t{it.text}')
            else:
                ps = it.parts or ['']
                tail = f' /* {it.tail} */' if it.tail is not None else ''
                pad = t + '\t\t'
                for k, p in enumerate(ps):
                    lead = f'{t}\t{it.key} = ' if k == 0 else pad
                    end = ';' + tail if k == len(ps) - 1 else ','
                    out.append(f'{lead}"{p}"{end}')
        out.append(f'{t}}}')
    emit(doc.root, 0)
    s = '\n'.join(out)
    if doc.trailer is not None:
        s += '\n' + doc.trailer
    return s


def loads(data):
    return parse(data)


def dumps(doc):
    return dump(doc).encode('latin1')
