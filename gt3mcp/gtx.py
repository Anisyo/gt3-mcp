"""High-level GT Designer3 project (.GTX) editing without the GUI.

    from gtx import Project
    p = Project.open(r'C:\\...\\proj.GTX')
    s = p.new_screen('B', 8, 'CLAUDE')            # or p.screen('B-4')
    s.text('Hello', 20, 10, size=24)
    s.lamp('M100', 20, 60, 120, 100, label='RUN')
    s.switch_bit('M100', 140, 60, 240, 100, mode='alt', label='START')
    s.switch_screen(1, 260, 60, 360, 100, label='MAIN')
    s.number('D100', 20, 120, 140, 150, digits=5)
    s.number_input('D102', 160, 120, 280, 150)
    p.save(r'C:\\...\\proj_new.GTX')               # marks edited screens for recompile

Recompile: GTD3 rebuilds compiled screen data (BAS/WIN*.A20) only for screens whose
A20 is missing (or listed in Trans.ini [Edit]) when a conversion runs
(Simulator Activate / Write to GOT, then Save). save() drops the A20 of every touched screen.
Colours are RGB565: '#FFFF' white, '#0' black, '#F800' red, '#7E0' green, '#1F' blue,
'#FFE0' yellow, '#BDF7' light grey, '#7BEF' grey.
"""
import ctypes
import os
import re

import gs1
import gt3dev

HERE = os.path.dirname(os.path.abspath(__file__))
_zip = {}
_lib = {}
_lib3 = {}
_ED = [2]     # edition of the project opened in this worker job (2 = GOT2000, 3 = GOT3000)


def _assets():
    from harvest import ASSETS
    return ASSETS


def _lib_index():
    if not _lib:
        import json
        f = os.path.join(_assets(), 'lib', 'index.json')
        if os.path.exists(f):
            _lib.update(json.load(open(f, encoding='utf-8')))
    return _lib


def _lib3_index():
    if not _lib3:
        import json
        f = os.path.join(_assets(), 'lib3', 'index.json')
        if os.path.exists(f):
            _lib3.update(json.load(open(f, encoding='utf-8')))
    return _lib3


def parts(filter='', edition=2):
    """library part titles available for image()/image_lamp() (harvested from this PC's projects: gt3_harvest)"""
    f = filter.lower()
    return sorted(t for t in (_lib3_index() if edition == 3 else _lib_index()) if f in t.lower())


APP2 = r'C:\Program Files (x86)\MELSOFT\GTD3_2000\App'
APP3 = r'C:\Program Files (x86)\MELSOFT\GTD3_3000\App'


def edition_of(path):
    """3 = GOT3000 (GT Designer3 GOT3000, .GTY), 2 = GOT2000 (.GTX)"""
    return 3 if os.path.splitext(path)[1].upper() == '.GTY' else 2


def _z(edition=None):
    if edition and not _zip:
        os.environ['GT3MCP_GTD3_APP'] = APP3 if edition == 3 else APP2
    if edition and _zip and _zip['APP'] != (APP3 if edition == 3 else APP2):
        raise RuntimeError('GOT2000 and GOT3000 projects cannot be opened in the same worker job')
    if not _zip:
        g = {}
        exec(open(os.path.join(HERE, 'gtx_zip.py'), encoding='utf-8').read(), g)
        _zip.update(g)
    return _zip


COLORS = {'white': '#FFFF', 'black': '#0', 'red': '#F800', 'green': '#7E0', 'blue': '#1F',
          'yellow': '#FFE0', 'lightgrey': '#BDF7', 'grey': '#7BEF', 'darkgrey': '#39E7',
          'cyan': '#7FF', 'magenta': '#F81F', 'orange': '#FC00', 'darkgreen': '#3E0',
          'darkred': '#8000', 'navy': '#10'}


COLORS888 = {'white': '#FFFFFF', 'black': '#000000', 'red': '#FF0000', 'green': '#00FF00', 'blue': '#0000FF',
             'yellow': '#FFFF00', 'lightgrey': '#BFBFBF', 'grey': '#7F7F7F', 'darkgrey': '#3F3F3F',
             'cyan': '#00FFFF', 'magenta': '#FF00FF', 'orange': '#FF8000', 'darkgreen': '#007F00',
             'darkred': '#800000', 'navy': '#000080'}


def rgb888(c):
    """GOT3000 colours: '#RRGGBB' | name | (r,g,b)"""
    if isinstance(c, (tuple, list)):
        return '#%02X%02X%02X' % tuple(c)
    c = COLORS888.get(str(c).lower(), c)
    if not re.fullmatch(r'#[0-9A-Fa-f]{6}', c):
        raise ValueError(f'GOT3000 colour must be a name or #RRGGBB, got {c!r}')
    return c.upper()


def rgb565(c):
    """'#F800' | 'red' | (r,g,b) -> '#XXXX'  (GOT3000 project: 24-bit '#RRGGBB' without leading zeros)"""
    if _ED[0] == 3:
        if c is None or c == '-1':
            return c
        if isinstance(c, (tuple, list)):
            v = (int(c[0]) << 16) | (int(c[1]) << 8) | int(c[2])
        else:
            s = COLORS888.get(str(c).lower(), str(c))
            v = int(s.lstrip('#'), 16)
        return '#%X' % v
    if isinstance(c, tuple):
        r, g, b = c
        return '#%X' % (((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3))
    if c is None:
        return None
    c = COLORS.get(str(c).lower(), c)
    return c if c.startswith('#') or c == '-1' else '#' + c


def txt(s):
    """python str -> GS1 value (UTF-8 bytes in a latin1 str, quotes/newlines escaped)"""
    s = s.replace('\\', '\\\\').replace('"', '\\"').replace('\r\n', '\n').replace('\n', '\\r\\n')
    return s.encode('utf-8').decode('latin1')


def untxt(v):
    return v.encode('latin1').decode('utf-8', 'replace').replace('\\r\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')


def dev(d, size=None, signed=True):
    """device name or raw token -> GS1 token"""
    if d is None:
        return None
    if re.match(r'^[0-9A-F]+\.[0-9A-F]+(@[0-9A-F]+\.[0-9A-F]+)?/[biuI]$', d):
        return d
    return gt3dev.encode(d, size, signed, _ED[0])


def _font(color, size=None, bold=False, num=False):
    """object font: GOT2000 outline gothic 'c,BO,1,24'; GOT3000 'c,BP,24x100%24' (numbers: no style)"""
    c = rgb565(color)
    if _ED[0] == 3:
        st = '' if num else ('BP' if bold else 'P')
        return f'{c},{st},{size}x100%{size}' if size else f'{c},{st}'
    return f"{c},{'BO' if bold else 'O'},1,{size}"


def _region(x1, y1, x2, y2):
    return f'{int(x1)},{int(y1)},{int(x2)},{int(y2)}'


def _switch_frame(x1, y1, x2, y2, color, on):
    """system-library 3D push frame 'Square_3D_Fixed Width_Push : Rect_7' (131,14 off / 131,13 on)"""
    f = gs1.Node('variable', 'ObjectFrame')
    f.set('ExLibFolderNo', '32767')
    f.set('Id', '131,13' if on else '131,14')
    f.set('Title', 'Square_3D_Fixed Width_Push : Rect_7')

    def r(d, pen=None, use=None, brush=None, d2=None):
        n = gs1.Node('class', 'Rectangle')
        if use:
            n.set('Use', use)
        n.set('Xglue', '1')
        n.set('Yglue', '1')
        if pen:
            n.set('Pen', pen)
        if brush:
            n.set('Brush', brush)
        a, b = d, (d if d2 is None else d2)
        n.set('Region', _region(x1 + a, y1 + a, x2 - b, y2 - b))
        f.items.append(n)
    if on:
        r(0, '#BDF7', d2=0); r(1, '#0', d2=1); r(2, '#0', d2=2); r(3, '#0', d2=3)
        r(3, color, 'C', f'{color},#0,8', d2=3)
    else:
        r(0, '#BDF7', d2=0); r(1, None, 'F', d2=1); r(2, '#0', d2=1)
        r(2, color, 'C', f'{color},#0,8', d2=2)
    return f


def _labels(text=None, layout='C,C'):
    """the 5 ObjectLabel slots GTD3 writes for lamps/switches (only centre carries text)"""
    out = []
    for lay in ('C,T,B', 'C,T,T', 'C,C', 'C,C,L', 'C,C,R'):
        n = gs1.Node('variable', 'ObjectLabel')
        if lay == 'C,C' and text:
            n.set('String', txt(text))
        n.set('Layout', lay)
        out.append(n)
    return out


class Screen:
    def __init__(self, project, sid, doc):
        self.p, self.id, self.doc = project, sid, doc

    @property
    def root(self):
        return self.doc.root

    @property
    def size(self):
        return tuple(int(v) for v in self.root.get('SizeXY', '800,480').split(','))

    # ---------------------------------------------------------------- query
    def objects(self):
        """top-level drawable objects (classes with an ObjectID / Region)"""
        return [n for n in self.root.children(kind='class')
                if n.name not in ('TemplateInformation',)]

    def describe(self):
        out = []
        for n in self.root.walk():
            if n.kind != 'class' or n is self.root:
                continue
            d = {'type': n.name, 'id': n.get('ObjectID')}
            for k in ('ObjectRegion', 'Region', 'Points'):
                if n.get(k):
                    d['region'] = n.get(k)
                    break
            devs = {}
            for sub in n.walk():
                for pr in sub.props():
                    for t in re.findall(r'(?<![0-9A-F])[0-9A-F]+\.[0-9A-F]+(?:@[0-9A-F]+\.[0-9A-F]+)?/[biuIF]2?', pr.value):
                        try:
                            nm = gt3dev.decode(t)[0]
                        except Exception:
                            nm = t
                        if nm:
                            devs.setdefault(pr.key, []).append(nm)
                    if pr.key == 'String' and pr.value:
                        d.setdefault('text', []).append(untxt(pr.value))
                    if pr.key == 'ScreenNo':
                        d['screen_no'] = pr.value
            if devs:
                d['devices'] = devs
            name = n.find('ObjectCommon')
            if name and name[0].get('UserName'):
                d['name'] = untxt(name[0].get('UserName'))
            out.append(d)
        return out

    # ---------------------------------------------------------------- build
    def _next_id(self):
        ids = [int(v) for n in self.root.walk() for v in [n.get('ObjectID')] if v and v.isdigit()]
        return max(ids + [10000]) + 1

    def _obj(self, cls, category, region=None, objregion=None, name=None):
        n = gs1.Node('class', cls)
        if category is not None:
            n.set('CategoryID', str(category))
        oid = str(self._next_id())
        n.set('ObjectID', oid)
        if self.p.ed == 2:
            n.set('AnchorNo', oid)
        if name:
            c = gs1.Node('variable', 'ObjectCommon')
            c.set('UserName', txt(name))
            n.items.append(c)
        if objregion:
            n.items.append(gs1.Prop('ObjectRegion', objregion))
        if region:
            n.items.append(gs1.Prop('Region', region))
        self.root.items.append(n)
        self.p._touch(self.id)
        return n

    def add(self, node):
        """append a raw gs1.Node (ObjectID/AnchorNo renumbered)"""
        oid = str(self._next_id())
        node.set('ObjectID', oid)
        if node.get('AnchorNo') is not None:
            node.set('AnchorNo', oid)
        self.root.items.append(node)
        self.p._touch(self.id)
        return node

    def remove(self, object_id):
        before = len(self.root.items)
        self.root.items = [it for it in self.root.items
                           if not (isinstance(it, gs1.Node) and it.get('ObjectID') == str(object_id))]
        self.p._touch(self.id)
        return before - len(self.root.items)

    def text(self, s, x, y, size=16, color='black', bold=False, width=None, height=None):
        """outline-gothic text; Region estimated (GTD3 re-measures on edit)"""
        lines = s.split('\n')
        w = width or int(max(len(l) for l in lines) * size * 0.6) + 2
        h = height or int(len(lines) * size * 1.0) + 2
        n = self._obj('Text', 3, region=_region(x, y, x + w, y + h))
        n.set('Font', _font(color, size, bold))
        n.set('String', txt(s))
        return n

    def rect(self, x1, y1, x2, y2, fill=None, line='black', corner=None):
        n = self._obj('Rectangle', 3)
        n.delete('AnchorNo')
        n.set('Pen', rgb565(line))
        if fill:
            n.set('Brush', f'{rgb565(fill)},#0,8')
        n.items.append(gs1.Prop('Region', _region(x1, y1, x2, y2)))
        if corner:
            n.set('ExType', '1')
            n.set('CornerSize', str(corner))
        return n

    def line(self, x1, y1, x2, y2, color='black'):
        n = self._obj('Line', 3)
        n.set('Pen', rgb565(color))
        n.set('Points', f'{{{int(x1)},{int(y1)};{int(x2)},{int(y2)}}}')
        return n

    def lamp(self, device, x1, y1, x2, y2, label=None, on='green', off='darkgrey', text_color='white',
             size=16, frame='lightgrey', name=None, shape='rect'):
        """shape 'rect' (flat rectangle, system library) or 'default' (GTD3's built-in oval lamp).
        GOT3000: library lamp (vector, recoloured, label inside); shape='figure' = figure lamp."""
        if self.p.ed == 3:
            return self._lamp3(device, x1, y1, x2, y2, label, on, off, text_color, size, frame,
                               shape if shape in ('figure',) else 'lib')
        r = _region(x1, y1, x2, y2)
        n = self._obj('Lamp', 2, objregion=r, name=name)
        n.set('ObjectType', 'B')
        n.set('MonitorDevice', dev(device))
        n.set('FigureType', 'F')
        n.set('FrameColor', rgb565(frame))
        n.set('AllRegion', r)
        n.set('IsSameOnOffTextSetting', '1')
        for case, col in (('off', off), ('on', on)):
            c = gs1.Node('variable', 'DisplayCase', note=case)
            c.set('LampFrame', rgb565(frame))
            c.set('LampBrush', f'{rgb565(col)},#0,8')
            c.set('Font', _font(text_color, size, True))
            if shape == 'rect':
                f = gs1.Node('variable', 'ObjectFrame')
                f.set('ExLibFolderNo', '32767')
                f.set('Id', '164,2')
                f.set('Title', 'Square_Frame_Variable Width : Rect_1')
                rr = gs1.Node('class', 'Rectangle')
                rr.set('Use', 'C')
                rr.set('Pen', rgb565(frame))
                rr.set('Brush', f'{rgb565(col)},#0,8')
                rr.set('Region', r)
                f.items.append(rr)
                c.items.append(f)
            c.items += _labels(label)
            n.items.append(c)
        return n

    LAMP3_DEFAULT = ('FA Material Lamp : L_01_0', 'FA Material Lamp : L_01_1')

    def _lamp3(self, device, x1, y1, x2, y2, label, on, off, text_color, size, frame, shape):
        """GOT3000 lamp. Default: Lamp object with the vector library frame GTD3 itself uses
        ('FA Material Lamp : L_01_0/_1', recoloured off/on, label inside). shape='figure' (or library part
        missing): figure lamp = Ellipse/Rectangle + LampAttribute (label not drawn)."""
        tok = dev(device)
        if not tok.endswith(('/b', '/b2')):
            raise ValueError('lamp needs a bit device (M, X, D100.b0 ...)')
        lib = _lib3_index()
        if shape != 'figure' and all(x in lib for x in self.LAMP3_DEFAULT):
            r = _region(x1, y1, x2, y2)
            n = self._obj('Lamp', 2, objregion=r)
            n.set('ObjectType', 'B')
            n.set('MonitorDevice', tok)
            n.set('FigureType', 'F')
            n.set('AllRegion', r)
            n.set('IsSameOnOffTextSetting', '1')
            for case, col, fr in (('off', off, self.LAMP3_DEFAULT[0]), ('on', on, self.LAMP3_DEFAULT[1])):
                c = gs1.Node('variable', 'DisplayCase', note=case)
                c.set('LampFrame', rgb565(frame))
                c.set('LampBrush', f'{rgb565(col)},#0,8')
                c.set('Font', _font(text_color, size, True))
                c.items.append(self._lib3_frame(fr, r, col))
                c.items += _labels(label)
                n.items.append(c)
            return n
        n = self._obj('Rectangle' if shape == 'rect' else 'Ellipse', 3)
        n.set('Layer', '0')
        n.set('Pen', rgb565(frame))
        n.set('Brush', f'{rgb565(off)},{rgb565(off)},8')
        n.set('Region', _region(x1, y1, x2, y2))
        la = gs1.Node('variable', 'LampAttribute')
        la.set('Device', tok)
        la.set('Pen', rgb565(frame))
        la.set('Brush', f'{rgb565(on)},{rgb565(on)},8')
        n.items.append(la)
        return n

    def bar(self, device, x1, y1, x2, y2, max=100, min=0, color='green', horizontal=True, bits32=False,
            name=None):
        """bar graph inside a white frame (system library Frame_3); GOT3000: plain bar graph (GTD3 default)"""
        if self.p.ed == 3:
            n = self._obj('BarGraph', 3, objregion=_region(x1, y1, x2, y2), name=name)
            n.set('MonitorDevices', f'{{{dev(device, 32 if bits32 else 16)}}}1')
            g = gs1.Node('variable', 'GraphSpec')
            g.set('InnerFrame', 'LBRT')
            if horizontal:
                g.set('IsHorizontal', '1')
            w = ((y2 - y1) if horizontal else (x2 - x1)) - 8
            g.set('GraphWidth', str(w if w > 4 else 4))
            g.set('GraphInterval', '50')
            g.set('Limit', f'I{int(max)},I{int(min)},I0')
            n.items.append(g)
            c = gs1.Node('variable', 'GraphCase', note='No. 1')
            c.set('Brush', f'{rgb565(color)},{rgb565(color)},8')
            n.items.append(c)
            return n
        n = self._obj('BarGraph', 3, objregion=_region(x1 + 10, y1, x2 - 9, y2), name=name)
        n.delete('AnchorNo')
        n.set('MonitorDevices', f'{{{dev(device, 32 if bits32 else 16)}}}1')
        g = gs1.Node('variable', 'GraphSpec')
        g.set('InnerFrame', 'LBRT')
        if horizontal:
            g.set('IsHorizontal', '1')
        g.set('GraphWidth', '27')
        g.set('GraphInterval', '50')
        g.set('Limit', f'I{int(max)},I{int(min)},I0')
        n.items.append(g)
        c = gs1.Node('variable', 'GraphCase', note='No. 1')
        c.set('Brush', f'{rgb565(color)},#0,8')
        n.items.append(c)
        f = gs1.Node('variable', 'ObjectFrame')
        f.set('ExLibFolderNo', '32767')
        f.set('Id', '66,3')
        f.set('Title', 'Frame : Frame_3')
        f.set('Region', _region(x1, y1, x2, y2))
        a = gs1.Node('class', 'Rectangle')
        a.set('Use', 'F')
        a.set('Brush', '#FFFF,#0,8')
        a.set('Region', _region(x1, y1, x2, y2))
        b = gs1.Node('class', 'Rectangle')
        b.set('Use', 'P')
        b.set('Pen', '#0')
        b.set('Brush', '#0,#0,8')
        b.set('Region', _region(x1 + 4, y1 + 1, x2 - 5, y2 - 3))
        f.items += [a, b]
        n.items.append(f)
        return n

    def status_text(self, device, off_text, on_text, x1, y1, x2, y2, size=20, off_color='black',
                    on_color='red', name=None):
        """text that changes with a bit (CommentPrint, direct strings)"""
        n = self._obj('CommentPrint', 3, objregion=_region(x1, y1, x2, y2), name=name)
        n.delete('AnchorNo')
        n.set('ObjectType', 'B')
        n.set('MonitorDevice', dev(device))
        n.set('Alignment', 'C')
        n.set('VAlignment', 'C')
        n.set('Font', f'-1,P,{size}x100%{size}' if self.p.ed == 3 else f'-1,O,1,{size}')
        n.set('CommentGroup', 'I1')
        if self.p.ed == 3:
            n.set('IsSameOnOffTextSetting', '0')
        for case, t, col in (('off', off_text, off_color), ('on', on_text, on_color)):
            c = gs1.Node('variable', 'DisplayCase', note=case)
            c.set('PlateColor', '-1')
            c.set('CommentNo', '-3')
            c.set('String', txt(t))
            c.set('OverrideCommentAttr', '1')
            c.set('CaseFont', f"{rgb565(col)},{'P' if self.p.ed == 3 else 'O'}")
            n.items.append(c)
        return n

    def circle(self, x1, y1, x2, y2, fill=None, line='black'):
        n = self._obj('Ellipse', 3)
        n.delete('AnchorNo')
        n.set('Pen', rgb565(line))
        if fill:
            n.set('Brush', f'{rgb565(fill)},#0,8')
        n.set('Region', _region(x1, y1, x2, y2))
        return n

    def clock(self, x1, y1, x2, y2, kind='time', size=24, color='black'):
        """GOT clock: kind 'time' (hh:mm:ss) or 'date' (yyyy/mm/dd)"""
        n = self._obj('ClockPrint', 3, objregion=_region(x1, y1, x2, y2))
        n.set('Font', _font(color, size, num=True) if self.p.ed == 3 else f'{rgb565(color)},O,1,{size}')
        n.set('FormatField', '2' if kind == 'time' else '1')
        n.set('DateFormat', '0')
        n.set('DateType', '0')
        n.set('Delimiter', '0' if kind == 'time' else '2')
        n.set('DatePadding', '#30')
        n.set('TimeType', '0')
        n.set('TimePadding', '#30')
        return n

    def ascii(self, device, x1, y1, x2, y2, chars=16, size=24, color='black', input=False, name=None):
        """ASCII string display (input=True: ASCII input); chars = string length"""
        n = self._obj('AsciiInput' if input else 'AsciiPrint', 3, objregion=_region(x1, y1, x2, y2), name=name)
        n.delete('AnchorNo')
        words = (int(chars) + 1) // 2
        n.set('MonitorDevices', f'{{{dev(device, 16, signed=False)}}}{words}')
        n.set('DisplayWidth', str(int(chars)))
        n.set('Font', _font(color, size, num=True) if self.p.ed == 3 else f'{rgb565(color)},O,1,{size}')
        return n

    def comment(self, device, group, x1, y1, x2, y2, size=20, color='black', name=None):
        """show comment No. = word device value from comment group <group>"""
        n = self._obj('CommentPrint', 3, objregion=_region(x1, y1, x2, y2), name=name)
        n.delete('AnchorNo')
        n.set('ObjectType', 'W')
        n.set('MonitorDevice', dev(device))
        n.set('Alignment', 'C')
        n.set('VAlignment', 'C')
        n.set('PreviewNo', '1')
        n.set('Font', f'-1,P,{size}x100%{size}' if self.p.ed == 3 else f'-1,O,1,{size}')
        n.set('CommentGroup', f'I{int(group)}')
        c = gs1.Node('variable', 'DisplayCase', note='normal')
        c.set('PlateColor', '-1')
        c.set('CommentNo', '-1')
        c.set('OverrideCommentAttr', '1')
        c.set('CaseFont', f"{rgb565(color)},{'P' if self.p.ed == 3 else 'O'}")
        n.items.append(c)
        return n

    def alarm_line(self, device, count, group, x1, y1, x2, y2, bg='white'):
        """simple alarm display: bits device..device+count-1, message = comment No. 1..count of <group>"""
        n = self._obj('SimpleAlarm', 3, objregion=_region(x1, y1, x2, y2))
        n.delete('AnchorNo')
        n.set('PlateColor', rgb565(bg))
        if self.p.ed == 2:
            n.set('Font', '-1,M,2')
        n.set('MonitorDevices', f'{{{dev(device)}}}{int(count)}')
        n.set('MessageCommentGroup', str(int(group)))
        return n

    def switch_window(self, window_no, x1, y1, x2, y2, label=None, slot=1, color='navy', text_color='white',
                      size=16, name=None):
        """open window screen <window_no> as overlap window <slot> (1|2); window_no=0 closes that slot"""
        n, a = self._switch('G', x1, y1, x2, y2, label, color, None, text_color, size, None, name)
        w = gs1.Node('variable', f'ScreenChangeActionWindow{int(slot)}')
        w.set('ScreenNo', str(int(window_no)))
        a.items.append(w)
        return n

    _BIT = {'set': 'BITS_SET', 'reset': 'BITS_RST', 'rst': 'BITS_RST', 'alt': 'BITS_ALT',
            'toggle': 'BITS_ALT', 'momentary': 'BITS_MOMENTARY', 'mmt': 'BITS_MOMENTARY'}
    _ORDER = ('{DATA,KEY,WORD,SET,RST,ALT,MMT,BAS,OV1,OV2,OV3,OV4,OV5,SP1,SP2,STAT,STAT_BAS,STAT_OV1,'
              'STAT_OV2,STAT_OV3,STAT_OV4,STAT_OV5,STAT_SP1,STAT_SP2,STAT_DLG,DLG}')

    SW3_DEFAULT = ('FA Material Switch : SW_03_0', 'FA Material Switch : SW_03_1')

    def _switch(self, otype, x1, y1, x2, y2, label, color, on_color, text_color, size, lamp, name, frames=None):
        r = _region(x1, y1, x2, y2)
        if self.p.ed == 3:
            fo, fn = frames or self.SW3_DEFAULT
            n = self._obj('TouchSwitch', 1, objregion=r, name=name)
            n.set('DisplayTrigger', f'DEVICE_ON;{dev(lamp)}' if lamp else 'NONE')
            n.set('ObjectType', otype)
            n.set('FigureType', 'F')
            n.set('AllRegion', r)
            n.set('ResponseRegion', r)
            n.set('Buzzer', 'A')
            n.set('IsSameOnOffTextSetting', '1')
            for case, typ, col, fr in (('off', '1', color, fo), ('on', '2', on_color or color, fn)):
                c = gs1.Node('variable', 'DisplayCase', note=case)
                c.set('Type', typ)
                c.set('SwitchBrush', '#0,#0,8')
                c.set('SwitchFrame', '#3FBFFF')
                c.set('Font', _font(text_color, size, True))
                c.items.append(self._lib3_frame(fr, r, col))
                c.items += _labels(label)
                n.items.append(c)
            a = gs1.Node('variable', 'Actions')
            a.set('Order', self._ORDER)
            n.items.append(a)
            return n, a
        n = self._obj('TouchSwitch', 1, objregion=r, name=name)
        n.set('DisplayTrigger', f'DEVICE_ON;{dev(lamp)}' if lamp else 'NONE')
        n.set('ObjectType', otype)
        n.set('FigureType', 'B')
        n.set('AllRegion', r)
        n.set('ResponseRegion', r)
        n.set('Buzzer', 'A')
        n.set('IsSameOnOffTextSetting', '1')
        for case, typ, col in (('off', '1', color), ('on', '2', on_color or color)):
            c = gs1.Node('variable', 'DisplayCase', note=case)
            c.set('Type', typ)
            c.set('SwitchBrush', f'{rgb565(col)},#0,8')
            c.set('SwitchFrame', '#FFFF')
            c.set('Font', _font(text_color, size, True))
            c.items.append(_switch_frame(x1, y1, x2, y2, rgb565(col), case == 'on'))
            c.items += _labels(label)
            n.items.append(c)
        a = gs1.Node('variable', 'Actions')
        a.set('Order', self._ORDER)
        n.items.append(a)
        return n, a

    def switch_bit(self, device, x1, y1, x2, y2, mode='momentary', label=None, color='navy', on_color='green',
                   text_color='white', size=16, lamp=None, name=None):
        """mode: set | reset | alt | momentary; lamp = device for ON display (default: none)"""
        n, a = self._switch('B', x1, y1, x2, y2, label, color, on_color, text_color, size, lamp, name)
        devs = device if isinstance(device, (list, tuple)) else [device]
        a.set('Action', f"{self._BIT[mode]};{{{','.join(dev(d) for d in devs)}}}")
        return n

    def switch_word(self, device, value, x1, y1, x2, y2, label=None, color='navy', text_color='white',
                    size=16, bits32=False, name=None):
        n, a = self._switch('D', x1, y1, x2, y2, label, color, None, text_color, size, None, name)
        w = gs1.Node('variable', 'WordAction')
        w.set('WriteDevice', dev(device, 32 if bits32 else 16))
        w.set('ImmediateValue', f'I{int(value)}')
        a.items.append(w)
        return n

    def switch_screen(self, screen_no, x1, y1, x2, y2, label=None, color='navy', text_color='white',
                      size=16, name=None):
        n, a = self._switch('G', x1, y1, x2, y2, label, color, None, text_color, size, None, name)
        w = gs1.Node('variable', 'ScreenChangeActionBase')
        w.set('ScreenNo', str(int(screen_no)))
        a.items.append(w)
        return n

    _FMT = {'dec': 'd,{d}', 'udec': 'u,{d}', 'hex': 'x,{d},0,#30', 'bin': 'b,{d}', 'oct': 'o,{d},0,#30',
            'real': 'f,{d},{dp}'}

    def number(self, device, x1, y1, x2, y2, fmt='dec', digits=5, decimals=2, size=24, color='black',
               bits32=False, name=None, _cls='NumberPrint'):
        r = _region(x1, y1, x2, y2)
        n = self._obj(_cls, 3, objregion=r, name=name)
        if _cls == 'NumberInput':
            n.delete('AnchorNo')
        tok = dev(device, 32 if bits32 or (fmt == 'real' and self.p.ed == 3) else 16, signed=fmt != 'udec')
        if fmt == 'real' and self.p.ed == 3:
            tok = tok.replace('/I2', '/F2')      # GOT3000 real = 'F' token
        n.set('MonitorDevice', tok)
        n.set('NumberFormat', self._FMT[fmt].format(d=digits, dp=decimals))
        n.set('Font', f'-1,,{size}x100%{size}' if self.p.ed == 3 else f'-1,T,1,{size},#0,-1,GTD2_7SEG')
        n.set('PreviewValueString', '123456' if self.p.ed == 3 else '0')
        c = gs1.Node('variable', 'DisplayCase', note='normal')
        c.set('PlateColor', '-1')
        c.set('CaseFont', rgb565(color))
        n.items.append(c)
        return n

    def number_input(self, device, x1, y1, x2, y2, **kw):
        return self.number(device, x1, y1, x2, y2, _cls='NumberInput', **kw)


    # ---------------------------------------------------------------- images / parts
    def _bin_name(self):
        e = self.p._entry(self.id)
        if e.get('ImagePath') is None:
            e.set('ImagePath', f'SRC-{self.id}.BIN', after='Path')
            self.p._touch('PROJECT')
        return e.get('ImagePath')

    def _bin_add(self, data):
        """append image bytes to the screen's BIN (4-byte aligned), return ImageFilePos 'off,len,idx'"""
        name = self._bin_name()
        b = self.p.read(name) if name in self.p.files else b''
        b = b or b''
        pad = (-len(b)) % 4
        off = len(b) + pad
        if not hasattr(self, '_img_next'):
            idx = 0
            for n in self.root.walk():
                for pr in n.props():
                    if pr.key == 'ImageFilePos' and not pr.value.startswith('@'):
                        idx = max(idx, int(pr.value.split(',')[2]))
            self._img_next = idx + 1
        idx = self._img_next
        self._img_next += 1
        self.p.write(name, b + b'\0' * pad + data)
        self.p._touch(self.id)
        return f'{off},{len(data)},{idx}'

    @staticmethod
    def _img_load(src):
        """src = file path or library part title (assets/lib/index.json) -> (bytes, kind, size, libmeta)"""
        meta = None
        if not os.path.exists(src):
            lib = _lib_index()
            if src not in lib:
                raise KeyError(f'no image file / library part: {src} (library parts come from gt3_harvest)')
            meta = lib[src]
            src = os.path.join(_assets(), 'lib', meta['file'])
        data = open(src, 'rb').read()
        if data.startswith(b'\x89PNG'):
            w, h = int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')
            return data, 'PngImage', (w, h), meta
        if data.startswith(b'\xff\xd8'):
            i = 2
            while i < len(data):
                mk, ln = data[i + 1], int.from_bytes(data[i + 2:i + 4], 'big')
                if mk in (0xC0, 0xC1, 0xC2):
                    h, w = int.from_bytes(data[i + 5:i + 7], 'big'), int.from_bytes(data[i + 7:i + 9], 'big')
                    return data, 'JpegImage', (w, h), meta
                i += 2 + ln
            raise ValueError(f'bad JPEG {src}')
        raise ValueError(f'only PNG/JPEG supported: {src}')

    def image(self, src, x1, y1, x2=None, y2=None):
        """PNG/JPEG file (or library part title) as a figure. Coordinates are inclusive.
        x2/y2 default = native size; PNG scales to any size, JPEG is always drawn at native size."""
        data, cls, (w, h), _ = self._img_load(src)
        if x2 is None or cls == 'JpegImage':
            x2, y2 = x1 + w - 1, y1 + h - 1
        n = self._obj(cls, 3)
        n.delete('AnchorNo')
        n.set('Region', _region(x1, y1, x2, y2))
        n.set('ImageFilePos', self._bin_add(data))
        return n

    def _img_frame(self, src, r):
        data, cls, _, meta = self._img_load(src)
        f = gs1.Node('variable', 'ObjectFrame')
        if meta:
            for k in ('ExLibFolderNo', 'Id'):
                f.set(k, meta[k])
            f.set('Title', txt(src))
            for k in ('ResizeFrameType', 'OriginalFrameWidth', 'ResizeFrameWidth'):
                if meta.get(k) is not None:
                    f.set(k, meta[k])
        im = gs1.Node('class', cls)
        im.set('Region', r)
        im.set('ImageFilePos', self._bin_add(data))
        f.items.append(im)
        return f

    def _lib3_frame(self, title, r, color=None):
        """GOT3000 library frame (vector or PNG) harvested from .GTY projects (gt3_harvest); color recolours
        vector parts (ParamColor)"""
        lib = _lib3_index()
        if title not in lib:
            raise KeyError(f'no GOT3000 library part {title!r}: run gt3_harvest on folders with .GTY projects '
                           f'({len(lib)} parts known)')
        meta = lib[title]
        data = open(os.path.join(_assets(), 'lib3', meta['file']), 'rb').read()
        f = gs1.Node('variable', 'ObjectFrame')
        f.set('UiLibId', meta['UiLibId'])
        f.set('Title', txt(title))
        for k in ('ResizeFrameType', 'OriginalFrameWidth', 'ResizeFrameWidth'):
            if meta.get(k) is not None:
                f.set(k, meta[k])
        im = gs1.Node('class', meta['cls'])
        im.set('Region', r)
        if meta['cls'] == 'GOTVectorImage':
            im.set('ParamColor', rgb565(color) if color else meta.get('ParamColor', '#0'))
        im.set('ImageFilePos', self._bin_add(data))
        f.items.append(im)
        return f

    def image_lamp(self, device, off_img, on_img, x1, y1, x2, y2, label=None, text_color='white', size=16,
                   name=None):
        """bit lamp whose off/on looks are PNG files or library parts (see gt3 parts list)"""
        r = _region(x1, y1, x2, y2)
        n = self._obj('Lamp', 2, objregion=r, name=name)
        n.set('ObjectType', 'B')
        n.set('MonitorDevice', dev(device))
        n.set('FigureType', 'F')
        n.set('AllRegion', r)
        n.set('IsSameOnOffTextSetting', '1')
        for case, img in (('off', off_img), ('on', on_img)):
            c = gs1.Node('variable', 'DisplayCase', note=case)
            c.set('Font', _font(text_color, size, True))
            c.items.append(self._lib3_frame(img, r) if self.p.ed == 3 and not os.path.exists(img)
                           else self._img_frame(img, r))
            c.items += _labels(label)
            n.items.append(c)
        return n

    def polygon(self, points, fill=None, line='black'):
        """points [(x,y),...]; closed automatically"""
        pts = [tuple(map(int, p)) for p in points]
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        n = self._obj('Polygon', 3)
        n.delete('AnchorNo')
        n.set('Points', '{' + ';'.join(f'{x},{y}' for x, y in pts) + '}')
        n.set('Pen', rgb565(line))
        if fill:
            n.set('Brush', f'{rgb565(fill)},#0,8')
        return n

    def polyline(self, points, color='black'):
        n = self._obj('Polyline', 3)
        n.delete('AnchorNo')
        if self.p.ed == 2:
            n.set('Use', 'F')
        n.set('Pen', rgb565(color))
        n.set('Points', '{' + ';'.join(f'{int(x)},{int(y)}' for x, y in points) + '}')
        return n

    def table(self, x1, y1, x2, y2, rows=4, cols=3, line='black', width=1):
        """grid of equal rows/cols (lines only; put text/numbers on top)"""
        n = self._obj('Table', 3)
        n.delete('AnchorNo')
        pen = f'{rgb565(line)},{width}' if width > 1 else rgb565(line)
        n.set('Pen', pen)
        n.set('GridPen', pen)
        n.set('Region', _region(x1, y1, x2, y2))
        n.set('IntervalType', '1')
        h, w = y2 - y1, x2 - x1
        if rows > 1:
            n.set('RowGridPos', '{' + ','.join(str(round(h * i / rows)) for i in range(1, rows)) + '}')
        if cols > 1:
            n.set('ColGridPos', '{' + ','.join(str(round(w * i / cols)) for i in range(1, cols)) + '}')
        return n

    def meter(self, device, x, y, max=100, min=0, warn_high=None, warn_low=None, bits32=False, name=None):
        """horizontal bar meter 'Bar Meter Vivid 1' (fixed 298x95) at x,y.
        GOT3000: round meter 'Circle Meter (Real)' (fixed 201x201) harvested from a .GTY"""
        if self.p.ed == 3:
            return self._meter3(device, x, y, max, min, warn_high, warn_low, bits32, name)
        mdir = os.path.join(_assets(), 'meter')
        if not os.path.exists(os.path.join(mdir, 'bar_meter.gs1')):
            raise FileNotFoundError('no bar meter template: run gt3_harvest on a project that uses '
                                    "'Bar Meter Vivid 1' (GTD3 library)")
        t = gs1.loads(open(os.path.join(mdir, 'bar_meter.gs1'), 'rb').read()).root
        x0, y0 = (int(v) for v in t.get('ObjectRegion').split(',')[:2])
        dx, dy = int(x) - x0, int(y) - y0

        def sh(v, n):
            vals = [int(a) for a in v.split(',')]
            return ','.join(str(a + (dx if i % 2 == 0 else dy)) for i, a in enumerate(vals[:n])) + \
                (',' + ','.join(map(str, vals[n:])) if len(vals) > n else '')
        for k in ('ObjectRegion', 'AllRegion'):
            t.set(k, sh(t.get(k), 4))
        gsn = t.find('GraphSpec')[0]
        for k in ('DataAreaPos', 'ScalePos1', 'WarnPos'):
            if gsn.get(k):
                gsn.set(k, sh(gsn.get(k), 2))
        sz = 'I' if bits32 else 'i'
        t.set('MonitorDevice', dev(device, 32 if bits32 else None))
        gsn.set('Limit', f'I{max},I{min}')
        gsn.set('Scale', f'11,11,1;I{max},I{min}')
        gsn.set('PreviewValue', f'I{(max + min) // 2}')
        gsn.set('Border1', f'U{warn_high if warn_high is not None else max},1')
        gsn.set('Border2', f'U{warn_low if warn_low is not None else min},1')
        cache = {}
        for sub in t.walk():
            v = sub.get('ImageFilePos')
            if v and v.startswith('@'):
                data = open(os.path.join(mdir, v[1:]), 'rb').read()
                sub.set('ImageFilePos', self._bin_add(data))
        t.delete('AnchorNo')
        if name:
            c = gs1.Node('variable', 'ObjectCommon'); c.set('UserName', txt(name)); t.items.insert(0, c)
        return self.add(t)

    def _meter3(self, device, x, y, max, min, warn_high, warn_low, bits32, name):
        mdir = os.path.join(_assets(), 'lib3')
        f = os.path.join(mdir, 'meter.gs2')
        if not os.path.exists(f):
            raise FileNotFoundError('no GOT3000 meter template: run gt3_harvest on a .GTY that has a graphical meter')
        t = gs1.loads(open(f, 'rb').read()).root
        x0, y0 = (int(v) for v in t.get('ObjectRegion').split(',')[:2])
        dx, dy = int(x) - x0, int(y) - y0

        def sh(v, n):
            vals = [int(a) for a in v.split(',')]
            return ','.join(str(a + (dx if i % 2 == 0 else dy)) if i < n else str(a) for i, a in enumerate(vals))
        for k in ('ObjectRegion', 'AllRegion'):
            t.set(k, sh(t.get(k), 4))
        g = t.find('GraphSpec')[0]
        for k in ('CenterPos', 'DataAreaPos'):
            if g.get(k):
                g.set(k, sh(g.get(k), 2))
        t.set('MonitorDevice', dev(device, 32 if bits32 else None))
        g.set('Limit', f'I{int(max)},I{int(min)}')
        g.set('Border1', f'I{int(warn_high if warn_high is not None else max)}')
        g.set('Border2', f'I{int(warn_low if warn_low is not None else min)}')
        g.set('PreviewValue', f'I{(int(max) + int(min)) // 2}')
        # cached dial renders (scale labels of the template range): dropped so GTD3 redraws them from
        # Limit/Border (verified in GTD3_3000: 0..200 dial after removal)
        t.items = [it for it in t.items if not (isinstance(it, gs1.Node)
                                                and it.name in ('FramePeriodImage', 'FrameCommaImage'))]
        for sub in t.walk():
            v = sub.get('ImageFilePos')
            if v and v.startswith('@'):
                sub.set('ImageFilePos', self._bin_add(open(os.path.join(mdir, v[1:]), 'rb').read()))
        if name:
            c = gs1.Node('variable', 'ObjectCommon'); c.set('UserName', txt(name)); t.items.insert(0, c)
        return self.add(t)

    def alarm_table(self, alarm_id, x1, y1, x2, y2, rows=8, title_color='black', text_color='black',
                    line='grey', columns=('occurred', 'comment', 'restored'), windows_font=True):
        """user-alarm history table for UserAlarm <alarm_id> (Project.user_alarm creates one)"""
        n = self._obj('AlarmDisplay', 3, objregion=_region(x1, y1, x2, y2))
        n.delete('AnchorNo')
        n.set('TouchMode', 'S')
        order = 0
        widths = {'occurred': 14, 'comment': 40, 'checked': 8, 'restored': 8}
        for col in columns:
            cls = {'occurred': 'OccurColumn', 'comment': 'CommentColumn', 'checked': 'CheckedColumn',
                   'restored': 'RestoredColumn'}[col]
            c = gs1.Node('variable', cls)
            c.set('DisplayOrder', str(order)); order += 1
            c.set('Title', col.upper()[:9])
            c.set('Width', str(widths[col]))
            if col != 'comment':
                for k, v in (('AllFormat', '0' if col == 'occurred' else '2'), ('DateFormat', '0'),
                             ('DateType', '0'), ('Delimiter', '0'),
                             *((('DatePadding', '#30'),) if self.p.ed == 3 and col == 'occurred' else ()),
                             ('TimeType', '0'), ('TimePadding', '#30')):
                    c.set(k, v)
            n.items.append(c)
        if self.p.ed == 3:      # layout of a real GT37 alarm display
            tc = gs1.Node('variable', 'TextColorSwitching'); tc.set('FixedColors', '{' + rgb565(text_color) + '}')
            n.items.append(tc)
            for k, v in (('TitleFont', _font(title_color)), ('AlarmFont', '-1'), ('CursorFont', rgb565(text_color)),
                         ('NumberofRows', str(rows)), ('DisplayHeadRow', '1'), ('LinePen', rgb565(line)),
                         ('Sort', '1'), ('SortMode', 'D'), ('ObservationUserAlarmID', str(alarm_id))):
                n.set(k, v)
            pf = self.p._entry(self.id)
            pf = pf.find('Profile') if pf is not None else None
            if pf:
                cur = {x for x in (pf[0].get('UseUserAlarmNos') or '{}').strip('{}').split(',') if x}
                pf[0].set('UseUserAlarmNos', '{' + ','.join(sorted(cur | {str(alarm_id)}, key=int)) + '}',
                          after='_UseUDMinchoFontCJK')
                self.p._touch('PROJECT')
            return n
        if windows_font:   # comments drawn with a Windows font -> Thai renders correctly
            n.set('IsUseWindowsFontComment', '1')
        tc = gs1.Node('variable', 'TextColorSwitching'); tc.set('FixedColors', '{' + rgb565(text_color) + '}')
        n.items.append(tc)
        for k, v in (('UserID', '1'), ('TitleFont', rgb565(title_color)), ('AlarmFont', '-1,B'),
                     ('CursorFont', '#FFFF'), ('NumberofRows', str(rows)), ('DisplayHeadRow', '1'),
                     ('SpaceXY', '0,8'), ('LinePen', rgb565(line)), ('Sort', '1'), ('SortMode', 'D'),
                     ('ObservationUserAlarmID', str(alarm_id))):
            n.set(k, v)
        return n


class Project:
    def __init__(self, path):
        self.ed = edition_of(path)
        z = _z(self.ed)
        self.path = path
        self.o = z['new_zio']()
        if not z['load'](self.o, path):
            raise IOError(f'cannot open {path}')
        self.files = {n: None for n in z['names'](self.o)}
        if 'SRC-PROJECT.GS2' in self.files:
            self.ed = 3
        self.sx = 'GS2' if self.ed == 3 else 'GS1'     # source text files
        self.cx = 'A30' if self.ed == 3 else 'A20'     # compiled files
        _ED[0] = self.ed
        self._screens = {}
        self.dirty = set()
        self.removed = set()
        self._cdocs = {}
        self.proj = gs1.loads(self.read(f'SRC-PROJECT.{self.sx}'))

    open = classmethod(lambda cls, path: cls(path))

    def read(self, name):
        if self.files.get(name) is None:
            self.files[name] = _z()['extract'](self.o, name)
        return self.files[name]

    def write(self, name, data):
        self.files[name] = data

    # ---------------------------------------------------------------- screens
    def entries(self):
        return self.proj.root.children('ScreenEntry')

    def screens(self):
        return [(e.get('Id'), untxt(e.get('Title', ''))) for e in self.entries()]

    def screen(self, sid):
        sid = sid.upper()
        if sid not in self._screens:
            e = self._entry(sid)
            if e is None:
                raise KeyError(f'no screen {sid}')
            self._screens[sid] = Screen(self, sid, gs1.loads(self.read(e.get('Path'))))
        return self._screens[sid]

    def _entry(self, sid):
        for e in self.entries():
            if e.get('Id') == sid:
                return e
        return None

    def _touch(self, sid):
        self.dirty.add(sid)

    def new_screen(self, kind, no, title='', size=None, background='#FFFF', clone=None):
        """kind 'B' base / 'W' window; clone='B-4' copies that screen's content"""
        sid = f'{kind.upper()}-{int(no)}'
        if self._entry(sid):
            raise ValueError(f'{sid} exists')
        clone_bin = None
        if clone:
            doc = gs1.loads(gs1.dumps(self.screen(clone).doc))
            ce = self._entry(clone.upper())
            if ce.get('ImagePath') and ce.get('ImagePath') in self.files:
                clone_bin = self.read(ce.get('ImagePath'))
        else:
            hdr = self.read(f'SRC-PROJECT.{self.sx}').decode('latin1').split('\n')[0]
            doc = gs1.Doc(hdr, gs1.Node('class', 'Screen'), '')
            r = doc.root
            r.set('Title', txt(title))
        if not clone and self.ed == 3:      # layout of a GT Designer3 (GOT3000) 1.401 screen
            if kind.upper() == 'B':
                r.set('WindowPreview', 'D,1,1,1,1,,1,1,1')
            r.set('TransparentColor', '-1')
            if kind.upper() == 'B':
                r.set('PopupAlarmSetting', 'B')
            if size is None:
                size = self.proj.root.get('BaseScreenSizeXY', '1024,768') if kind.upper() == 'B' else '318,176'
            r.set('SizeXY', size if isinstance(size, str) else f'{size[0]},{size[1]}')
            r.set('IsUseCommonDesign', '1')
            r.set('Background', rgb888('white' if background == '#FFFF' else background))
            att = gs1.Node('variable', 'Attribute')
            att.items.append(gs1.Node('class', 'ScriptSetting'))
            kw = gs1.Node('class', 'ScreenKeyWindowCustom')
            kw.set('IsPrioritizedScreenSettingForKeyCursorMove', '0')
            att.items.append(kw)
            att.items.append(gs1.Node('class', 'TriggerAction'))
            r.items.append(att)
            if not title:
                r.delete('Title')
        elif not clone:
            if kind.upper() == 'B':
                r.set('WindowPreview', 'D,1,1,1,1')
            if size is None:
                size = self.proj.root.get('BaseScreenSizeXY', '800,480') if kind.upper() == 'B' else '400,240'
            r.set('SizeXY', size if isinstance(size, str) else f'{size[0]},{size[1]}')
            r.set('TransparentColor', '#BDE0')
            if kind.upper() == 'B':
                r.set('PopupAlarmSetting', 'B')
            bg = rgb565(background)
            r.set('Background', f'{bg},{bg},8')
            att = gs1.Node('variable', 'Attribute')
            for c in ('ScriptSetting', 'ScreenKeyWindowCustom', 'TriggerAction'):
                att.items.append(gs1.Node('class', c))
            r.items.append(att)
        if title:
            doc.root.set('Title', txt(title))
        path = f'SRC-{sid}.{self.sx}'
        e = gs1.Node('class', 'ScreenEntry')
        e.set('Id', sid)
        if title or self.ed == 2:
            e.set('Title', txt(title))
        if kind.upper() == 'B':
            e.set('WindowPreview', 'D,1,1,1,1,,1,1,1' if self.ed == 3 else 'D,1,1,1,1')
        e.set('Path', path)
        if clone_bin is not None:
            e.set('ImagePath', f'SRC-{sid}.BIN')
            self.files[f'SRC-{sid}.BIN'] = clone_bin
        # insert after the last entry of the same kind (keeps B before W)
        root = self.proj.root
        order = {'B': 0, 'W': 1}

        def key(i):
            k, n_ = i.split('-')
            return (order.get(k, 2), int(n_))
        pos = None
        for i, it in enumerate(root.items):
            if isinstance(it, gs1.Node) and it.name == 'ScreenEntry':
                if key(it.get('Id')) < key(sid):
                    pos = i + 1
                elif pos is None:
                    pos = i
        root.items.insert(len(root.items) if pos is None else pos, e)
        self.files[path] = gs1.dumps(doc)
        s = Screen(self, sid, doc)
        self._screens[sid] = s
        self._touch(sid)
        self._touch('PROJECT')
        return s

    # ---------------------------------------------------------------- common settings / alarms
    def common(self):
        if not hasattr(self, '_common'):
            self._common = gs1.loads(self.read(f'SRC-COMMON.{self.sx}'))
        return self._common

    # GOT3000 keeps alarm observation / logging / recipe in their own SRC-*.GS2, named in SRC-PROJECT
    PATH_ORDER3 = ('CommonSettingPath', 'AlarmObservationPath', 'LoggingPath', 'RecipePath', 'ApplicationLogPath')

    def set_path(self, key, value):
        r = self.proj.root
        if r.get(key) is None:
            prev = [k for k in self.PATH_ORDER3[:self.PATH_ORDER3.index(key)] if r.get(k) is not None]
            r.set(key, value, after=prev[-1] if prev else None)
            self._touch('PROJECT')
        return r.get(key)

    def side(self, key, fname, cls, create=True):
        """(path, doc) of a GOT3000 side file (AlarmObservationPath -> SRC-ALARM.GS2 ...)"""
        path = self.proj.root.get(key)
        if path and path in self.files:
            return path, gs1.loads(self.read(path))
        if not create:
            return None, None
        hdr = self.read(f'SRC-PROJECT.{self.sx}').decode('latin1').split('\n')[0]
        return self.set_path(key, fname), gs1.Doc(hdr, gs1.Node('class', cls), '')

    def user_alarms(self):
        if self.ed == 3:
            _, d = self.side('AlarmObservationPath', 'SRC-ALARM.GS2', 'AlarmObservation', create=False)
            ao = [d.root] if d else []
        else:
            ao = self.common().root.find('AlarmObservation')
        out = []
        for u in (ao[0].children('UserAlarm') if ao else []):
            out.append({'id': int(u.get('UserAlarmID')), 'devices': u.get('AlarmDevices'),
                        'comment_group': u.get('GeneralCommentGroup'), 'comment_no': u.get('GeneralCommentNo')})
        for a in out:
            m = re.match(r'\{([^}]+)\}(\d+)', a['devices'] or '')
            if m:
                a['devices'] = f'{gt3dev.decode(m[1])[0]} x{m[2]}'
            elif a['devices']:      # explicit list {tok,tok,...}
                a['devices'] = [gt3dev.decode(x)[0] for x in a['devices'].strip('{}').split(',')]
        return out

    def user_alarm(self, device, count, comment_group, first_comment=1, alarm_id=None):
        """add a user alarm observation: <count> bits from <device> (M600 ...), message = comment
        <first_comment>+i of <comment_group>. Returns the alarm id for Screen.alarm_table()."""
        if self.ed == 3:
            apath, adoc = self.side('AlarmObservationPath', 'SRC-ALARM.GS2', 'AlarmObservation')
            ao = adoc.root
        else:
            root = self.common().root
            ao = root.find('AlarmObservation')
            if ao:
                ao = ao[0]
            else:
                ao = gs1.Node('class', 'AlarmObservation')
                root.items.insert(0, ao)
        used = [int(u.get('UserAlarmID')) for u in ao.children('UserAlarm')]
        aid = alarm_id or (max(used + [0]) + 1)
        if aid in used:
            raise ValueError(f'user alarm id {aid} exists')
        tok = dev(device)
        if not tok.endswith('/b'):
            raise ValueError('user_alarm needs a bit device (M, X, B, D100.b0 ...)')
        u = gs1.Node('variable', 'UserAlarm')
        g3 = self.ed == 3     # GOT3000 layout as in a real GT37 project (mode N, alarm name)
        for k, v in (('AlarmMode', 'N' if g3 else 'H'), ('ActionBufferFull', 'D'),
                     ('BufferCapacity', '1,100' if g3 else '3,100'), ('UserAlarmID', str(aid)),
                     *((('UserAlarmName', f'Alarm{aid}'),) if g3 else ()), ('Cycle', '20'), ('GeneralCommentGroup', str(comment_group)),
                     ('AlarmDevices', f'{{{tok}}}{count}')):
            u.set(k, v)
        u.set('Details', '{' + ','.join(['1'] * count) + '}')
        if first_comment == 1:
            u.set('GeneralCommentNo', f'{{1}}{count}')
        else:
            u.set('GeneralCommentNo', '{' + ','.join(str(first_comment + i) for i in range(count)) + '}')
        u.set('MiddleCommentNo', '{' + ','.join(['0'] * count) + '}')
        u.set('HigherCommentNo', '{' + ','.join(['0'] * count) + '}')
        for _ in range(count):
            el = gs1.Node('variable', 'Element')
            for k, v in (('Level', '1'), ('Group', '1'), ('ResetValue', 'I0'), ('BitTransition', 'R')):
                el.set(k, v)
            u.items.append(el)
        ao.items.append(u)
        if self.ed == 3:
            self.files[apath] = gs1.dumps(adoc)
            if 'Trans.ini' in self.files:
                import settings
                settings._trans(self, {('Edit', 'ALARMOBS'): '1', ('Delete', 'ALARMOBS'): '0'})
            self._touch('PROJECT')
        else:
            self._touch('COMMON')
        return aid

    # ---------------------------------------------------------------- comment groups
    def comment_groups(self):
        return [int(e.get('GroupNo')) for e in self.proj.root.children('CommentEntry')]

    def _centry(self, g):
        for e in self.proj.root.children('CommentEntry'):
            if e.get('GroupNo') == str(g):
                return e
        return None

    def comments(self, g):
        e = self._centry(g)
        if e is None:
            raise KeyError(f'no comment group {g}')
        doc = self._cdocs.get(g) or gs1.loads(self.read(e.get('Path')))
        self._cdocs[g] = doc
        out = {}
        for c in doc.root.children('CommentData'):
            out[int(c.arg)] = [untxt(c.get(k, '')) for k in ('String', 'String2', 'String3', 'String4')]
        return out

    def set_comments(self, g, items, replace=False):
        """items {no: text | [col1..col4]}; creates the group if missing; text None deletes the row"""
        g = int(g)
        e = self._centry(g)
        if e is None:
            e = gs1.Node('class', 'CommentEntry')
            e.set('GroupNo', str(g))
            e.set('Path', f'SRC-C-{g}.{self.sx}')
            ncol = 1 if self.ed == 3 else 4      # GOT3000 entries: Column1 only, no UseHQFont
            for i in range(1, ncol + 1):
                e.set(f'Column{i}', '0')
            if self.ed == 2:
                e.set('UseHQFont', '0')
            root = self.proj.root
            last = [i for i, it in enumerate(root.items) if isinstance(it, gs1.Node) and it.name in ('CommentEntry', 'ScreenEntry')]
            if self.ed == 3 and not any(root.items[i].name == 'CommentEntry' for i in last):
                last = [i for i, it in enumerate(root.items) if isinstance(it, gs1.Prop)
                        and it.key in self.PATH_ORDER3] or last
            root.items.insert(last[-1] + 1 if last else len(root.items), e)
            hdr = self.read(f'SRC-PROJECT.{self.sx}').decode('latin1').split('\n')[0]
            doc = gs1.Doc(hdr, gs1.Node('class', 'Comment'), '')
            for i in range(1, ncol + 1):
                doc.root.set(f'Column{i}', '0')
            self._cdocs[g] = doc
            self._touch('PROJECT')
        self.comments(g)
        doc = self._cdocs[g]
        rows = {int(c.arg): c for c in doc.root.children('CommentData')}
        if replace:
            doc.root.items = [it for it in doc.root.items if not (isinstance(it, gs1.Node) and it.name == 'CommentData')]
            rows = {}
        for no, val in items.items():
            no = int(no)
            if val is None:
                if no in rows:
                    doc.root.items.remove(rows.pop(no))
                continue
            cols = [val] if isinstance(val, str) else list(val)
            c = rows.get(no)
            if c is None:
                c = gs1.Node('variable', 'CommentData', arg=str(no))
                rows[no] = c
            c.items = []
            for k, v in zip(('String', 'String2', 'String3', 'String4'), cols):
                if v:
                    c.set(k, txt(v))
        # keep rows sorted by number
        doc.root.items = [it for it in doc.root.items if not (isinstance(it, gs1.Node) and it.name == 'CommentData')] + \
            [rows[k] for k in sorted(rows)]
        self.dirty.add(f'C-{g}')

    def delete_screen(self, sid):
        sid = sid.upper()
        e = self._entry(sid)
        if not e:
            raise KeyError(sid)
        self.proj.root.items.remove(e)
        for f in (e.get('Path'), e.get('ImagePath')):
            if f:
                self.files.pop(f, None)
        self._drop_compiled(sid)
        self._screens.pop(sid, None)
        self._touch('PROJECT')

    def _a20(self, sid):
        kind, no = sid.split('-')
        return f"{'BAS' if kind == 'B' else 'WIN'}{int(no):05d}.{self.cx}"

    def _drop_compiled(self, sid):
        a = self._a20(sid)
        for f in (a, 'PKG-' + a):
            self.files.pop(f, None)

    def _mark_trans(self):
        """Trans.ini [Edit] Base=/Window= lists the screens GTD3 recompiles on the next conversion"""
        ed = {'B': set(), 'W': set(), 'C': set()}
        for sid in self.dirty:
            if sid.startswith('C-'):
                ed['C'].add(int(sid[2:]))
            elif sid not in ('PROJECT', 'COMMON') and self._entry(sid) is not None:
                k, n = sid.split('-')
                ed.setdefault(k, set()).add(int(n))
        common = 'COMMON' in self.dirty
        if not (ed['B'] or ed['W'] or ed['C'] or common) or 'Trans.ini' not in self.files:
            return
        raw = self.read('Trans.ini')
        bom = raw.startswith(b'\xff\xfe')
        t = raw.decode('utf-16')
        out, sect = [], None
        for line in t.split('\r\n'):
            if line.startswith('['):
                sect = line
            elif sect == '[Edit]':
                if common and line.startswith('Common='):
                    line = 'Common=1'
                for k, key in (('B', 'Base='), ('W', 'Window='), ('C', 'ExComment=')):
                    if line.startswith(key) and ed[k]:
                        cur = {int(x) for x in line[len(key):].split(',') if x.strip().isdigit()}
                        line = key + ','.join(str(x) for x in sorted(cur | ed[k]))
            out.append(line)
        enc = '\r\n'.join(out).encode('utf-16-le')
        self.files['Trans.ini'] = (b'\xff\xfe' if bom else b'') + enc

    # ---------------------------------------------------------------- save
    def save(self, path, encrypt=True):
        for sid in self.dirty:
            if sid.startswith('C-'):
                g = int(sid[2:])
                self.files[self._centry(g).get('Path')] = gs1.dumps(self._cdocs[g])
                self.files.pop(f'CMTGR{g:03d}.{self.cx}', None)
                continue
            if sid == 'PROJECT':
                continue
            if sid == 'COMMON':
                self.files[f'SRC-COMMON.{self.sx}'] = gs1.dumps(self._common)
                continue
            if sid in self._screens:
                e = self._entry(sid)
                self.files[e.get('Path')] = gs1.dumps(self._screens[sid].doc)
                self._drop_compiled(sid)
        self.files[f'SRC-PROJECT.{self.sx}'] = gs1.dumps(self.proj)
        self._mark_trans()
        z = _z(self.ed)
        o = z['new_zio']()
        keep = []
        for n in list(self.files):
            d = self.read(n)
            buf = ctypes.create_string_buffer(d, len(d))
            keep.append(buf)
            if not z['addbuf'](o, buf, len(d), n, 0):
                raise IOError(f'add {n}')
        if os.path.exists(path):
            os.remove(path)
        if not z['saveas'](o, path, 1 if encrypt else 0):
            raise IOError(f'save {path}')
        return path
