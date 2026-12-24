"""Project-level settings of a GT Designer3 (GOT2000) project: GOT type, PLC connection, security,
logging, recipe, project script. Formats decoded from GTD3 1.33x probe diffs (Dec 2026).

Read: settings(p).  Edit: functions below, called by worker op handlers; they mark the project
dirty (COMMON / PROJECT / Trans.ini) so Project.save() writes everything.

GOT type change is NOT offered: GTD3 converts the whole project (screens, common, G2COMSET,
window counts) - do it in GTD3 (Common > GOT Type Setting).
"""
import glob
import os
import re

import gs1
import gt3dev

GTD3_APP = r'C:\Program Files (x86)\MELSOFT\GTD3_2000\App'
GTD3_APP3 = r'C:\Program Files (x86)\MELSOFT\GTD3_3000\App'

# PLC models whose switch was verified offline (Driver 4081 Ethernet, same device codes)
PLC_TYPES = {'iQ-R': 82, 'iQ-F': 84}
# Ethernet unit type (G2ETHCOM Type=) -> default port / protocol GTD3 fills in
UNIT_TYPES = {'RCPU': (22, 5006, 'UDP'), 'FX5CPU': (24, 5562, 'TCP')}
UNIT_FOR_PLC = {82: 'RCPU', 84: 'FX5CPU'}


# ------------------------------------------------------------------ GTD3 tables (read at runtime)
_got = {}
_plc = {}


def got_types():
    """GOTId -> {name, size}; from gotmgr.inf of GT Designer3 GOT2000 + GOT3000"""
    if not _got:
        for app in (GTD3_APP, GTD3_APP3):
            f = os.path.join(app, 'gotmgr.inf')
            if not os.path.exists(f):
                continue
            for ln in open(f, encoding='latin1'):
                if ln.startswith((';', '!')) or ',' not in ln:
                    continue
                c = [x.strip() for x in ln.split(',')]
                if len(c) > 7 and c[1].isdigit():
                    m = re.search(r'base=(\d+x\d+)', ln)
                    _got.setdefault(int(c[1]), {'name': c[4], 'size': m[1] if m else None})
    return _got


def plc_types(edition=2):
    """PLCId -> display name; from ExtData/Plg/*plc.conf of the matching GT Designer3"""
    key = edition
    if key not in _plc:
        d = _plc[key] = {}
        app = GTD3_APP3 if edition == 3 else GTD3_APP
        for f in glob.glob(os.path.join(app, 'ExtData', 'Plg', '*plc.conf')):
            t = open(f, encoding='utf-8', errors='replace').read()
            en = t.split('<lang code_page="932">')[0]
            names = dict(re.findall(r'<string index="(\d+)" entity="([^"]*)"', en))
            for pid, sno in re.findall(r'plc_id_no="(\d+)" string_no="(\d+)"', t):
                d.setdefault(int(pid), names.get(sno, '?'))
    return _plc[key]


# ------------------------------------------------------------------ small helpers
def _tok(d, signed=True, bits=None):
    if re.match(r'^[0-9A-F]+\.[0-9A-F]+/[biuIF]2?$', d):
        return d
    import gtx
    return gt3dev.encode(d, bits, signed, gtx._ED[0])


def _name(tok):
    try:
        return gt3dev.decode(tok)[0]
    except Exception:
        return tok


def trigger(spec):
    """'cycle:500ms' | 'cycle:2s' | 'rise:M10' | 'always' | 'none' -> GS1 trigger
    (only forms seen in real projects / GTD3 probes; falling edge etc. = set in GTD3)"""
    if spec in (None, '', 'none'):
        return 'NONE'
    k, _, v = str(spec).partition(':')
    k = k.lower()
    if k == 'always':
        return 'ALWAYS'
    if k == 'cycle':
        if not re.fullmatch(r'\d+(ms|s)', v):
            raise ValueError("cycle trigger like 'cycle:500ms' or 'cycle:2s'")
        return f'CYCLE;{v}'
    if k == 'rise':
        t = _tok(v)
        if not t.endswith(('/b', '/b2')):
            raise ValueError('rise trigger needs a bit device')
        return f'DEVICE_RISE;{t}'
    raise ValueError(f'unknown trigger {spec!r} (cycle:500ms | rise:M10 | always | none)')


def untrigger(v):
    if not v or v == 'NONE':
        return 'none'
    if v == 'ALWAYS':
        return 'always'
    k, _, a = v.partition(';')
    if k == 'CYCLE':
        return f'cycle:{a}'
    if k.startswith('DEVICE_'):
        return f'{k[7:].lower()}:{_name(a)}'
    return v


def _pkg(p):
    f = p.proj.root.get('ProjectFolderName') or ''
    for n in p.proj.root.walk():
        f = f or n.get('ProjectFolderName') or ''
    return (f.split('\\')[-1] or 'Package1')


def _hdr(p):
    return p.read(f'SRC-PROJECT.{p.sx}').decode('latin1').split('\n')[0]


# INI (UTF-8 or UTF-16 with BOM) ----------------------------------------------
def _ini_load(p, name):
    raw = p.read(name)
    if raw.startswith(b'\xff\xfe'):
        u16, t = 'bom', raw[2:].decode('utf-16-le')
    elif raw[1:2] == b'\x00':
        u16, t = 'le', raw.decode('utf-16-le')
    else:
        u16, t = None, raw.decode('utf-8', 'replace')
    nl = '\r\n' if '\r\n' in t else '\n'
    return t.split(nl), u16, nl


def _ini_get(lines, sect, key):
    cur = None
    for ln in lines:
        if ln.startswith('['):
            cur = ln.strip()[1:-1]
        elif cur == sect and ln.split('=', 1)[0] == key:
            return ln.split('=', 1)[1]
    return None


def _ini_set(p, name, changes):
    """changes {(section, key): value}; key must exist (no new keys: GTD3 owns the layout)"""
    lines, u16, nl = _ini_load(p, name)
    cur, done = None, set()
    for i, ln in enumerate(lines):
        if ln.startswith('['):
            cur = ln.strip()[1:-1]
        elif '=' in ln and (cur, ln.split('=', 1)[0]) in changes:
            k = ln.split('=', 1)[0]
            lines[i] = f'{k}={changes[(cur, k)]}'
            done.add((cur, k))
    miss = set(changes) - done
    if miss:
        raise KeyError(f'{name}: no {sorted(miss)}')
    t = nl.join(lines)
    p.files[name] = ((b'\xff\xfe' if u16 == 'bom' else b'') + t.encode('utf-16-le')) if u16 else t.encode('utf-8')


def _ip(s):
    a = [int(x) for x in s.split('.')]
    if len(a) != 4 or any(not 0 <= x <= 255 for x in a):
        raise ValueError(f'bad IP {s}')
    return '.'.join(map(str, a))


def _iphex(s):
    a = [int(x) for x in s.split('.')]
    return '0x%02X%02X%02X%02X' % tuple(a)


def _iq_set(p, fn):
    """GUI-IQPARAM.TXT line rewrite: fn(section, line) -> line"""
    if 'GUI-IQPARAM.TXT' not in p.files:
        return
    lines, u16, nl = _ini_load(p, 'GUI-IQPARAM.TXT')
    cur = None
    for i, ln in enumerate(lines):
        if ln.startswith('['):
            cur = ln.strip()[1:-1]
        else:
            lines[i] = fn(cur, ln)
    p.files['GUI-IQPARAM.TXT'] = nl.join(lines).encode('utf-8')


def _trans(p, edits):
    """Trans.ini {(section, key): value}"""
    if 'Trans.ini' in p.files:
        _ini_set(p, 'Trans.ini', edits)


# ------------------------------------------------------------------ security password cipher
_KA, _KB = [31, 16, 7], [5, 19, 26]


def pw_encode(pw):
    if not 1 <= len(pw) <= 32 or any(not 32 <= ord(c) < 127 for c in pw):
        raise ValueError('password: 1-32 printable ASCII characters')
    f = lambda s, k: ''.join(chr((ord(c) - 32 + k[i % 3]) % 95 + 32) for i, c in enumerate(s))
    e = f(pw[0::2], _KA) + f(pw[1::2], _KB)
    if '"' in e or '\\' in e:
        raise ValueError('this password encodes to a quote/backslash (GS1 escaping unverified): choose another')
    return e


def pw_decode(e):
    n = (len(e) + 1) // 2
    g = lambda s, k: ''.join(chr((ord(c) - 32 - k[i % 3]) % 95 + 32) for i, c in enumerate(s))
    a, b = g(e[:n], _KA), g(e[n:], _KB)
    return ''.join(a[i // 2] if i % 2 == 0 else b[i // 2] for i in range(len(e)))


# ------------------------------------------------------------------ read
def settings(p, reveal=False):
    r = p.proj.root
    g = 'G3' if p.ed == 3 else 'G2'
    gid, pid = int(r.get('GOTId') or 0), int(r.get('PLCId') or 0)
    out = {'edition': 'GOT3000' if p.ed == 3 else 'GOT2000',
           'got': {'id': gid, **got_types().get(gid, {}), 'screen_size': r.get('BaseScreenSizeXY')},
           'plc': {'id': pid, 'name': plc_types(p.ed).get(pid)}}
    if f'{g}COMSET.INI' in p.files:
        lines = _ini_load(p, f'{g}COMSET.INI')[0]
        out['plc']['driver'] = _ini_get(lines, 'Ethernet IF1 Setting', 'Driver') or \
            _ini_get(lines, 'Standard IF-4 Setting', 'Driver')
        out['plc']['got_port'] = _ini_get(lines, 'Ethernet IF1 Setting', 'GotPortE71')
    if f'{g}ETHCOM.INI' in p.files:
        lines = _ini_load(p, f'{g}ETHCOM.INI')[0]
        typ = _ini_get(lines, 'CH1_ID1', 'Type')
        unit = next((k for k, v in UNIT_TYPES.items() if str(v[0]) == typ), typ) if p.ed == 2 else typ
        out['plc'].update({'ip': _ini_get(lines, 'CH1_ID1', 'IPAddress'),
                           'port': _ini_get(lines, 'CH1_ID1', 'PortNo'),
                           'protocol': _ini_get(lines, 'CH1_ID1', 'Protocol'),
                           'unit_type': unit,
                           'net_no': _ini_get(lines, 'CH1_ID1', 'NetworkNo'),
                           'station': _ini_get(lines, 'CH1_ID1', 'PcNo')})
    if f'{g}GOTID.INI' in p.files:
        lines = _ini_load(p, f'{g}GOTID.INI')[0]
        if p.ed == 3:
            out['got'].update({'ip': _ini_get(lines, 'Ethernet_Port1', 'IPAddress'),
                               'subnet': _ini_get(lines, 'Ethernet_Port1', 'SubnetMask'),
                               'gateway': _ini_get(lines, 'Ethernet_Comm', 'Gateway')})
        else:
            s = 'Ethernet_BuiltIn_Comm'
            out['got'].update({'ip': _ini_get(lines, s, 'IPAddress'), 'subnet': _ini_get(lines, s, 'SubnetMask'),
                               'gateway': _ini_get(lines, s, 'Gateway')})
    if p.ed == 3:
        out['note'] = 'GOT3000: operator accounts/passwords (OTHRPASSINF.G3G, binary) are not decoded'
        c = p.common().root if 'SRC-COMMON.GS2' in p.files else None
        prm = c.children('Parameter') if c else []
        oa = prm[0].children('OperatorAuthentication') if prm else []
        lvd = oa[0].get('LevelExternalNotificationDevice') if oa else None
        out['security'] = {'auth_type': prm[0].get('AuthType') if prm else None,
                           'level_device': _name(lvd) if lvd else None}
        out['scripts'] = []
        src = {tf.arg: tf for st in (c.children('ScriptText') if c else []) for tf in st.children('TextFile')}
        for ss in (c.children('ScriptSetting') if c else []):
            for s in ss.children('Script'):
                tf = src.get(s.get('No'))
                out['scripts'].append({'no': int(s.get('No')), 'trigger': untrigger(s.get('Trigger')),
                                       'name': tf.get('ScriptName') if tf else None,
                                       'text': _unesc(tf.get('ScriptSource')) if tf else None})
        _, ld = p.side('LoggingPath', '', '', create=False)
        out['logging'] = _loggings([ld.root] if ld else [])
        out['recipes'] = _recipes(p)
        out['user_alarms'] = p.user_alarms()
        return out
    if 'SRC-COMMON.GS1' not in p.files:
        return out
    c = p.common().root
    prm = c.children('Parameter')
    if prm:
        pv = prm[0].children('Parameters')
        lv = {it.key: it.value for it in (pv[0].props() if pv else [])}
        out['security'] = {'level_device': _name(prm[0].get('LevelDevice') or ''),
                           'levels': {k: (pw_decode(v) if reveal else '***') for k, v in lv.items()}}
    out['logging'] = _loggings(c.children('Logging'))
    out['scripts'] = []
    files = {}
    for st in c.children('ScriptText'):
        for tf in st.children('TextFile'):
            files[tf.arg] = tf.get('PathName')
    for ss in c.children('ScriptSetting'):
        for s in ss.children('Script'):
            no = s.get('No')
            f = files.get(no)
            out['scripts'].append({'no': int(no), 'trigger': untrigger(s.get('Trigger')), 'file': f,
                                   'text': p.read(f).decode('utf-8', 'replace') if f in p.files else None})
    out['recipes'] = _recipes(p)
    return out


def _loggings(containers):
    out = []
    for lg in containers:
        for s in lg.children('LoggingSetting'):
            cn = s.children('ControlNotification')
            db = s.children('DeviceBlock')
            m = re.match(r'\{([^}]+)\}(\d+)', db[0].get('Devices', '') if db else '')
            out.append({'no': int(s.arg), 'name': s.get('LoggingName'),
                        'devices': f'{_name(m[1])} x{m[2]}' if m else None,
                        'device_blocks': len(db),
                        'trigger': untrigger(cn[0].get('LoggingTrigger') if cn else None),
                        'records': s.get('LoggingNumber'), 'files': s.get('LimitFileNumber')})
    return out


def _recipes(p):
    r = p.proj.root
    out = []
    if r.get('RecipePath') and r.get('RecipePath') in p.files:
        rd = gs1.loads(p.read(r.get('RecipePath')))
        for e in rd.root.children('Element'):
            d = gs1.loads(p.read(e.get('Path'))).root if e.get('Path') in p.files else None
            db = d.children('DeviceBlock') if d else []
            m = re.match(r'\{([^}]+)\}(\d+)', db[0].get('Devices', '') if db else '')
            out.append({'no': int(e.arg), 'title': e.get('Title'),
                        'devices': f'{_name(m[1])} x{m[2]}' if m else None, 'device_blocks': len(db),
                        'records': d.get('RecordCount') if d else None,
                        'read': untrigger(e.get('ReadTrigger1')), 'write': untrigger(e.get('WriteTrigger1')),
                        'record_no_device': _name(e.get('RecordNoDevice')) if e.get('RecordNoDevice') else None})
    return out


# ------------------------------------------------------------------ edit: common-setting classes
def _cls(root, name, before=None, after=None):
    """find or create a class under CommonSetting; new one goes before class <before> /
    after class <after> / at the end"""
    f = root.children(name)
    if f:
        return f[0]
    n = gs1.Node('class', name)
    idx = None
    for i, it in enumerate(root.items):
        if isinstance(it, gs1.Node):
            if before and it.name == before:
                idx = i
                break
            if after and it.name == after:
                idx = i + 1
    root.items.insert(len(root.items) if idx is None else idx, n)
    return n


def _sec3(p):
    """GOT3000: class Parameter { AuthType; variable OperatorAuthentication {...} }"""
    c = p.common().root
    prm = _cls(c, 'Parameter', before='KeyWindowCustom')
    oa = prm.children('OperatorAuthentication')
    if not oa:
        oa = [gs1.Node('variable', 'OperatorAuthentication')]
        prm.items.append(oa[0])
    return prm, oa[0]


def security(p, level_device, passwords):
    """Level-mode security: level_device (word holding the current level) + passwords
    {level: password} (levels 1-15). Replaces the whole password table.
    GOT3000: operator authentication - only the 'store operator security level to device' word is
    written; operator accounts/passwords live in OTHRPASSINF.G3G (binary) -> GTD3 Operator Management."""
    if p.ed == 3:
        if passwords:
            raise NotImplementedError('GOT3000 has no level-password table: passwords belong to operator accounts '
                                      '(binary OTHRPASSINF.G3G) - set them in GTD3 Common > Operator Management')
        _, oa = _sec3(p)
        oa.set('LevelExternalNotificationDevice', _tok(level_device, signed=False))
        p._touch('COMMON')
        return {'level_device': level_device}
    c = p.common().root
    lv = {int(k): v for k, v in passwords.items()}
    if any(not 1 <= k <= 15 for k in lv):
        raise ValueError('levels 1..15')
    prm = _cls(c, 'Parameter', before='PrintFormat')
    prm.items = []
    prm.set('LevelDevice', _tok(level_device, signed=False))
    pv = gs1.Node('variable', 'Parameters')
    for k in sorted(lv):
        pv.items.append(gs1.Prop(str(k), pw_encode(lv[k])))
    prm.items.append(pv)
    prm.items.append(gs1.Node('variable', 'OperatorAuthentication'))
    p._touch('COMMON')
    return {'levels': sorted(lv)}


def security_off(p):
    if p.ed == 3:
        _, oa = _sec3(p)
        oa.items = [it for it in oa.items if not (isinstance(it, gs1.Prop) and it.key == 'LevelExternalNotificationDevice')]
        p._touch('COMMON')
        return {'removed': True}
    c = p.common().root
    c.items = [it for it in c.items if not (isinstance(it, gs1.Node) and it.name == 'Parameter')]
    p._touch('COMMON')
    return {'removed': True}


def _buf_delta(c, d):
    v = c.get('BufferingSizeCommon')
    if v is not None:
        c.set('BufferingSizeCommon', str(max(0, int(v) + d)))


def logging_add(p, name, device, count=1, trigger_='cycle:1s', records=100, files=10, buffer=2,
                signed=True, bits32=False):
    """logging of <count> words from <device>; file output to the GOT SD card (LOGnnnnn)"""
    c = p.common().root
    if p.ed == 3:       # GOT3000: own file SRC-LOGGING.GS2 (class Logging)
        lpath, ldoc = p.side('LoggingPath', 'SRC-LOGGING.GS2', 'Logging')
        lg = ldoc.root
    else:
        lg = _cls(c, 'Logging', after='ClockSetting')
    used = [int(s.arg) for s in lg.children('LoggingSetting')]
    no = max(used + [0]) + 1
    if len(name) > 16 or not re.fullmatch(r'[\x20-\x7e]+', name) or '"' in name or '\\' in name:
        raise ValueError('logging name: up to 16 ASCII characters')
    s = gs1.Node('variable', 'LoggingSetting', arg=str(no))
    pkg = _pkg(p)
    for k, v in (('LoggingName', name), ('LoggingNumber', str(records)), ('LimitFileNumber', str(files)),
                 ('DeviceCount', str(count)), ('IsFileOutputAttribute', '1'),
                 ('BufferCapacity', f'{buffer},100'), ('ActionBufferFull', 'S'), ('StoreTrigger', 'NONE'),
                 ('LogFileName', f'X:\\{pkg}\\LOG{no:05d}\\LOG{no:05d}')):
        s.set(k, v)
    if p.ed == 3:
        df = gs1.Node('variable', 'DateFormat')
        for k, v in (('AllFormat', '0'), ('DateFormat', '0'), ('DateType', '0'), ('Delimiter', '0'),
                     ('DatePadding', '#30'), ('TimeType', '0'), ('TimePadding', '#30')):
            df.set(k, v)
        s.items.append(df)
    cn = gs1.Node('variable', 'ControlNotification')
    cn.set('LoggingTrigger', trigger(trigger_))
    db = gs1.Node('variable', 'DeviceBlock')
    db.set('Devices', f'{{{_tok(device, signed, 32 if bits32 else None)}}}{count}')
    s.items += [cn, db]
    lg.items.append(s)
    if p.ed == 3:
        p.files[lpath] = gs1.dumps(ldoc)
        _trans(p, {('Edit', 'LOGGING'): '1', ('Delete', 'LOGGING'): '0'})
        p._touch('PROJECT')
        return {'logging_no': no}
    _buf_delta(c, buffer)
    p._touch('COMMON')
    return {'logging_no': no}


def logging_remove(p, no):
    if p.ed == 3:
        lpath, ldoc = p.side('LoggingPath', 'SRC-LOGGING.GS2', 'Logging', create=False)
        for s in (ldoc.root.children('LoggingSetting') if ldoc else []):
            if s.arg == str(no):
                ldoc.root.items.remove(s)
                p.files[lpath] = gs1.dumps(ldoc)
                _trans(p, {('Edit', 'LOGGING'): '1'})
                return {'removed': no}
        raise KeyError(f'no logging {no}')
    c = p.common().root
    for lg in c.children('Logging'):
        for s in lg.children('LoggingSetting'):
            if s.arg == str(no):
                m = re.match(r'(\d+)', s.get('BufferCapacity') or '0')
                lg.items.remove(s)
                _buf_delta(c, -int(m[1]))
                if not lg.children('LoggingSetting'):
                    c.items.remove(lg)
                p._touch('COMMON')
                return {'removed': no}
    raise KeyError(f'no logging {no}')


def _esc(text):
    t = text.replace('\r\n', '\n')
    return t.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\r\\n').replace('\t', '    ')


def _unesc(v):
    return re.sub(r'\\(.)', lambda m: {'r': '\r', 'n': '\n', 't': '\t'}.get(m[1], m[1]), v or '')


def _esc_parts(text):
    """escaped value split into <=80-char quoted parts, never cutting an escape sequence"""
    v, parts = _esc(text), []
    while len(v) > gs1.WRAP:
        n = gs1.WRAP
        while n > 1 and v[n - 1] == '\\' and (len(v[:n]) - len(v[:n].rstrip('\\'))) % 2:
            n -= 1
        parts.append(v[:n])
        v = v[n:]
    return parts + [v]


def script_add(p, text, trigger_='rise:M0', no=None):
    """project script (GT Designer3 script language, e.g. '[w:D100] = [w:D100] + 1;')"""
    if not re.fullmatch(r'[\x09\x0a\x0d\x20-\x7e]*', text):
        raise ValueError('script text: ASCII only (Thai in comments unverified)')
    c = p.common().root
    ss = _cls(c, 'ScriptSetting', before='ScriptText')
    used = [int(s.get('No')) for s in ss.children('Script')]
    no = int(no or (max(used + [0]) + 1))
    if no in used:
        raise ValueError(f'script {no} exists')
    s = gs1.Node('variable', 'Script')
    s.set('DeviceType', 'i')
    s.set('No', str(no))
    s.set('Trigger', trigger(trigger_))
    ss.items.append(s)
    st = _cls(c, 'ScriptText')
    tf = gs1.Node('variable', 'TextFile', arg=str(no))
    pos = max([i + 1 for i, it in enumerate(st.items) if isinstance(it, gs1.Node) and it.name == 'TextFile'] + [0])
    st.items.insert(pos, tf)
    if p.ed == 3:       # GOT3000: source inline in SRC-COMMON, C-escaped (GUI probe 24 Dec)
        tf.set('ScriptName', f'Script{no}')
        tf.items.append(gs1.Prop('ScriptSource', parts=_esc_parts(text)))
        p._touch('COMMON')
        return {'script_no': no}
    tf.set('PathName', f'Script{no}.txt')
    if st.get('IsScriptDataInProject') is None:
        st.set('IsScriptDataInProject', '1')
    p.files[f'Script{no}.txt'] = text.replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii')
    p._touch('COMMON')
    return {'script_no': no}


def script_remove(p, no):
    c = p.common().root
    for ss in c.children('ScriptSetting'):
        for s in ss.children('Script'):
            if s.get('No') == str(no):
                ss.items.remove(s)
                if not ss.children('Script'):
                    c.items.remove(ss)
    for st in c.children('ScriptText'):
        for tf in st.children('TextFile'):
            if tf.arg == str(no):
                st.items.remove(tf)
                p.files.pop(tf.get('PathName'), None)
    p._touch('COMMON')
    return {'removed': no}


# ------------------------------------------------------------------ recipe (advanced recipe)
def recipe_add(p, title, device, count=1, records=3, read=None, write=None, record_no_device=None,
               signed=True):
    """advanced recipe: <count> words from <device>, <records> records (values entered on the GOT /
    in GTD3); read/write = bit triggers ('M51' or 'rise:M51'), record_no_device = word with record No."""
    r = p.proj.root
    hdr = _hdr(p)
    path = r.get('RecipePath')
    if path and path in p.files:
        rd = gs1.loads(p.read(path))
    else:
        path = f'SRC-ADRECIPE.{p.sx}'
        rd = gs1.Doc(hdr, gs1.Node('class', 'RecipeSettings'), '')
        if p.ed == 3:
            p.set_path('RecipePath', path)
        else:
            r.set('RecipePath', path, after='CommonSettingPath')
    used = [int(e.arg) for e in rd.root.children('Element')]
    no = max(used + [0]) + 1
    if len(title) > 32 or not re.fullmatch(r'[\x20-\x7e]+', title) or '"' in title or '\\' in title:
        raise ValueError('recipe title: up to 32 ASCII characters')
    e = gs1.Node('variable', 'Element', arg=str(no))
    e.set('Path', f'SRC-ADR-{no}.{p.sx}')
    e.set('Title', title)
    e.set('RecipeFileName', f'X:\\{_pkg(p)}\\recipe\\ARP{no:05d}')
    for k, v in (('ReadTrigger1', read), ('WriteTrigger1', write)):
        if v:
            e.set(k, trigger(v if ':' in v else f'rise:{v}'))
    if record_no_device:
        e.set('RecordNoDevice', _tok(record_no_device, signed=False))
    e.set('RecordCountCache', str(records))
    rd.root.items.append(e)
    d = gs1.Doc(hdr, gs1.Node('class', 'Recipe'), '')
    d.root.set('DeviceCount', str(count))
    d.root.set('RecordCount', str(records))
    rh = gs1.Node('variable', 'RecordHeaders')
    rh.items.append(gs1.Comment('/* No. = "IsValueNone,IsValueProtect;Comment"; */'))
    for i in range(1, records + 1):
        rh.items.append(gs1.Prop(str(i), '1,0'))
    db = gs1.Node('variable', 'DeviceBlock')
    db.set('Devices', f'{{{_tok(device, signed)}}}{count}')
    db.set('DisplayType', '1')
    d.root.items += [rh, db]
    p.files[path] = gs1.dumps(rd)
    p.files[f'SRC-ADR-{no}.{p.sx}'] = gs1.dumps(d)
    nos = ','.join(str(x) for x in sorted(used + [no]))
    _trans(p, {('Edit', 'ADVRECIPECOMMON'): '1', ('Edit', 'ADVRECIPE'): nos, ('Delete', 'ADVRECIPECOMMON'): '0'})
    p._touch('PROJECT')
    return {'recipe_no': no}


# ------------------------------------------------------------------ PLC / GOT connection
def plc(p, type=None, ip=None, unit=None, station=None):
    """CH1 Ethernet controller: type 'iQ-R'|'iQ-F', PLC ip, unit 'RCPU'|'FX5CPU'.
    Port/protocol follow the unit type (GTD3 forces them: RCPU 5006/UDP, FX5CPU 5562/TCP).
    Device codes are NOT converted (D/M/X/Y are the same on iQ-R and iQ-F; check special ranges)."""
    r = p.proj.root
    res = {}
    eth = {}
    if p.ed == 3:       # GOT3000: IP / station only (G3ETHCOM.INI holds the only copy)
        if type or unit:
            raise NotImplementedError('GOT3000: controller type / unit not editable yet (GTD3 Controller Setting)')
        if ip:
            eth[('CH1_ID1', 'IPAddress')] = _ip(ip)
        if station:
            eth[('CH1_ID1', 'PcNo')] = str(int(station))
        _ini_set(p, 'G3ETHCOM.INI', eth)
        p._touch('PROJECT')
        return {'ethernet': {k[1]: v for k, v in eth.items()}}
    if type:
        if type not in PLC_TYPES:
            raise ValueError(f'type: {list(PLC_TYPES)} (others: change in GTD3 Controller Setting)')
        pid = PLC_TYPES[type]
        r.set('PLCId', str(pid))
        _iq_set(p, lambda s, ln: f'ConnectCPU={pid}' if s == 'Comm CH1' and ln.startswith('ConnectCPU=') else ln)
        res['plc_id'] = pid
        unit = unit or UNIT_FOR_PLC[pid]
    if unit:
        if unit not in UNIT_TYPES:
            raise ValueError(f'unit: {list(UNIT_TYPES)}')
        code, dport, dproto = UNIT_TYPES[unit]
        eth[('CH1_ID1', 'Type')] = str(code)
        eth[('CH1_ID1', 'PortNo')] = str(dport)
        eth[('CH1_ID1', 'Protocol')] = dproto
    if ip:
        eth[('CH1_ID1', 'IPAddress')] = _ip(ip)
    if station:
        eth[('CH1_ID1', 'PcNo')] = str(int(station))
    if eth:
        _ini_set(p, 'G2ETHCOM.INI', eth)
        lines = _ini_load(p, 'G2ETHCOM.INI')[0]
        g = lambda k: _ini_get(lines, 'CH1_ID1', k)

        def fix(s, ln):
            if s == 'Ethernet CH1' and ln.startswith('Item='):
                return f"Item={g('NetworkNo')},{g('PcNo')},{_iphex(g('IPAddress'))},{g('Type')}"
            return ln
        _iq_set(p, fix)
        res['ethernet'] = {k[1]: v for k, v in eth.items()}
    p._touch('PROJECT')
    return res


def got_ip(p, ip=None, subnet=None, gateway=None):
    """GOT built-in Ethernet port address (GOT3000: port 1, gateway in Ethernet_Comm)"""
    ch = {}
    if p.ed == 3:
        for sec, k, v in (('Ethernet_Port1', 'IPAddress', ip), ('Ethernet_Port1', 'SubnetMask', subnet),
                          ('Ethernet_Comm', 'Gateway', gateway)):
            if v:
                ch[(sec, k)] = _ip(v)
        _ini_set(p, 'G3GOTID.INI', ch)
        return {k[1]: v for k, v in ch.items()}
    s = 'Ethernet_BuiltIn_Comm'
    if ip:
        ch[(s, 'IPAddress')] = _ip(ip)
    if subnet:
        ch[(s, 'SubnetMask')] = _ip(subnet)
    if gateway:
        ch[(s, 'Gateway')] = _ip(gateway)
    _ini_set(p, 'G2GOTID.INI', ch)
    if ip:
        def fix(sec, ln):
            if sec == 'Comm CH1' and ln.startswith('Ethernet='):
                a = ln[9:].split(',')
                if len(a) > 2:
                    a[2] = _iphex(ip)
                return 'Ethernet=' + ','.join(a)
            return ln
        _iq_set(p, fix)
    return {k[1]: v for k, v in ch.items()}
