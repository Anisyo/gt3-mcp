"""32-bit worker: every .GTX access runs here (zipmgr.dll is a 32-bit GT Designer3 DLL).
usage: python32 -I worker.py job.json out.json
"""
import json
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gs1      # noqa: E402
import gt3dev   # noqa: E402
from gtx import Project, untxt, txt, dev, edition_of   # noqa: E402

TOK = re.compile(r'(?<![0-9A-F])([0-9A-F]+)\.([0-9A-F]+)(@[0-9A-F]+\.[0-9A-F]+)?/([biuIF])(2?)')


def _rstrip(v):
    v = list(v)
    while v and not v[-1]:
        v.pop()
    return v


def _info(p):
    r = p.proj.root
    return {'edition': 'GOT3000' if p.ed == 3 else 'GOT2000', 'got_id': r.get('GOTId'), 'plc_id': r.get('PLCId'), 'size': r.get('BaseScreenSizeXY'),
            'version': r.get('SoftwareVersionString'),
            'screens': [{'id': s, 'title': t} for s, t in p.screens()],
            'user_alarms': p.user_alarms() if f'SRC-COMMON.{p.sx}' in p.files else [],
            'comment_groups': p.comment_groups(),
            'files': len(p.files)}


def _devices(p, screens=None):
    out = []
    for sid, title in p.screens():
        if screens and sid not in screens:
            continue
        s = p.screen(sid)
        for o in s.root.children(kind='class'):
            for sub in o.walk():
                for pr in sub.props():
                    for m in TOK.finditer(pr.value):
                        try:
                            name, size = gt3dev.decode(m.group(0))
                        except Exception as e:
                            name, size = f'?{m.group(0)}', 0
                        if name:
                            out.append([sid, o.get('ObjectID'), o.name, pr.key, name])
    return out


_SCHEMA = None


def check_screen(scr):
    """compare a screen against the schema learned from 42 real projects: unknown class/variable/key"""
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.load(open(os.path.join(HERE, 'schema.json'), encoding='utf-8'))
    K, C = _SCHEMA['keys'], _SCHEMA['children']
    warn = []

    def rec(nd, stack):
        key = stack[-1] if nd.kind == 'class' else '/'.join(stack[-2:])
        oid = nd.get('ObjectID') or ''
        for it in nd.items:
            if isinstance(it, gs1.Node):
                if key in C and f'{it.kind}:{it.name}' not in C[key]:
                    warn.append(f'{key}{"#" + oid if oid else ""}: unknown {it.kind} {it.name}')
                    continue
                rec(it, stack + [it.name] if it.kind == 'variable' else [it.name])
            elif key in K and it.key not in K[key]:
                warn.append(f'{key}{"#" + oid if oid else ""}: unknown property {it.key}')
    rec(scr.root, ['Screen'])
    return warn


def _classes(scr):
    import collections
    c = collections.Counter()
    for n in scr.root.walk():
        if n.kind == 'class' and n is not scr.root:
            c[n.name] += 1
    return c


def _shift(token, frm, to, count):
    """move token inside [frm, frm+count) to the same offset from 'to' (same type+station)"""
    m = TOK.fullmatch(token)
    code, addr, st, size = int(m[1], 16), int(m[2], 16), m[3] or '', m[4] + (m[5] or '')
    f = TOK.fullmatch(dev(frm))
    t = TOK.fullmatch(dev(to))
    if int(f[1], 16) != code or (f[3] or '') != st:
        return token
    base = code & 0x7FFF if code & 0x8000 else (code & 0xFF if code in gt3dev.G3_GOT.values() else code)
    word = gt3dev.CODES[base][1]
    unit = 16 if word else 1
    lo = int(f[2], 16)
    hi = lo + count * unit
    if not (lo <= addr < hi):
        return token
    new = int(t[2], 16) + (addr - lo)
    return f'{int(t[1], 16):X}.{new:X}{t[3] or ""}/{size}'


GOT3000_OK = {'new_screen', 'delete_screen', 'set_title', 'add_raw', 'remove', 'move', 'set', 'replace_device',
              'replace_text', 'set_raw', 'add', 'user_alarm', 'comments_set', 'logging_add', 'logging_remove',
              'recipe_add', 'plc', 'got_ip', 'security', 'script_add', 'script_remove'}
# drawing types whose GOT3000 layout was checked against a real GT37 project
GOT3000_ADD = {'text', 'rect', 'line', 'circle', 'polygon', 'clock', 'ascii', 'number', 'number_input', 'lamp',
               'switch_bit', 'switch_word', 'switch_screen', 'switch_window', 'image', 'image_lamp', 'alarm_table',
               'bar', 'meter', 'comment', 'status_text', 'alarm_line', 'table', 'polyline'}


def _apply(p, op):
    k = op.pop('op')
    import settings as S
    if p.ed == 3 and k not in GOT3000_OK:
        raise NotImplementedError(f"'{k}' is not available for GOT3000 projects yet (object/setting formats not "
                                  f"verified); available: {sorted(GOT3000_OK)}")
    if p.ed == 3 and k == 'add' and op.get('type') not in GOT3000_ADD:
        raise NotImplementedError(f"add type '{op.get('type')}' not available for GOT3000 yet; "
                                  f"available: {sorted(GOT3000_ADD)}")
    if k == 'security':
        if op.get('off'):
            return S.security_off(p)
        return S.security(p, op['level_device'], op.get('passwords') or {})
    if k == 'logging_add':
        return S.logging_add(p, op['name'], op['device'], op.get('count', 1), op.get('trigger', 'cycle:1s'),
                             op.get('records', 100), op.get('files', 10), op.get('buffer', 2),
                             op.get('signed', True), op.get('bits32', False))
    if k == 'logging_remove':
        return S.logging_remove(p, op['no'])
    if k == 'script_add':
        return S.script_add(p, op['text'], op.get('trigger', 'always'), op.get('no'))
    if k == 'script_remove':
        return S.script_remove(p, op['no'])
    if k == 'recipe_add':
        return S.recipe_add(p, op['title'], op['device'], op.get('count', 1), op.get('records', 3),
                            op.get('read'), op.get('write'), op.get('record_no_device'), op.get('signed', True))
    if k == 'plc':
        return S.plc(p, op.get('type'), op.get('ip'), op.get('unit'), op.get('station'))
    if k == 'got_ip':
        return S.got_ip(p, op.get('ip'), op.get('subnet'), op.get('gateway'))
    if k == 'new_screen':
        s = p.new_screen(op['kind'], op['no'], op.get('title', ''), op.get('size'), op.get('background', '#FFFF'),
                         op.get('clone'))
        return {'created': s.id}
    if k == 'delete_screen':
        p.delete_screen(op['screen'])
        return {'deleted': op['screen']}
    if k == 'set_title':
        s = p.screen(op['screen'])
        s.root.set('Title', txt(op['title']))
        p._entry(s.id).set('Title', txt(op['title']))
        p._touch(s.id)
        return {'ok': True}
    if k == 'add':
        s = p.screen(op.pop('screen'))
        typ = op.pop('type')
        fn = {'text': s.text, 'rect': s.rect, 'line': s.line, 'lamp': s.lamp, 'switch_bit': s.switch_bit,
              'switch_word': s.switch_word, 'switch_screen': s.switch_screen, 'number': s.number,
              'number_input': s.number_input, 'bar': s.bar, 'status_text': s.status_text,
              'circle': s.circle, 'clock': s.clock, 'ascii': s.ascii, 'comment': s.comment,
              'alarm_line': s.alarm_line, 'switch_window': s.switch_window, 'image': s.image,
              'image_lamp': s.image_lamp, 'polygon': s.polygon, 'polyline': s.polyline, 'table': s.table,
              'meter': s.meter, 'alarm_table': s.alarm_table}[typ]
        args = op.pop('args', [])
        n = fn(*args, **op)
        return {'id': n.get('ObjectID'), 'type': n.name}
    if k == 'add_raw':
        s = p.screen(op['screen'])
        doc = gs1.loads('dummy\n' + op['gs1'].encode('utf-8').decode('latin1'))
        n = s.add(doc.root)
        return {'id': n.get('ObjectID')}
    if k == 'remove':
        s = p.screen(op['screen'])
        return {'removed': s.remove(op['id'])}
    if k == 'move':
        s = p.screen(op['screen'])
        n = [o for o in s.root.children() if o.get('ObjectID') == str(op['id'])][0]
        dx, dy = int(op.get('dx', 0)), int(op.get('dy', 0))
        for sub in n.walk():
            for pr in sub.props():
                if pr.key in ('Region', 'ObjectRegion', 'AllRegion', 'ResponseRegion'):
                    v = [int(x) for x in pr.value.split(',')]
                    pr.value = f'{v[0]+dx},{v[1]+dy},{v[2]+dx},{v[3]+dy}'
                elif pr.key == 'Points':
                    pts = re.findall(r'(-?\d+),(-?\d+)', pr.value)
                    pr.value = '{' + ';'.join(f'{int(a)+dx},{int(b)+dy}' for a, b in pts) + '}'
        p._touch(s.id)
        return {'ok': True}
    if k == 'set':
        s = p.screen(op['screen'])
        objs = [o for o in s.root.walk() if o.get('ObjectID') == str(op['id'])]
        if not objs:
            raise KeyError(f"object {op['id']} not on {op['screen']}")
        n = objs[0]
        for name in (op.get('path') or '').split('/'):
            if name:
                n = n.children(name)[int(op.get('index', 0))] if name in [c.name for c in n.children()] else n
        val = op['value']
        if op.get('device'):
            val = dev(val)
        elif op.get('text'):
            val = txt(val)
        if val is None:
            n.delete(op['prop'])
        else:
            n.set(op['prop'], str(val))
        p._touch(s.id)
        return {'ok': True}
    if k == 'replace_device':
        frm, to, count = op['from'], op['to'], int(op.get('count', 1))
        n = 0
        for sid, _ in p.screens():
            if op.get('screens') and sid not in op['screens']:
                continue
            s = p.screen(sid)
            hit = False
            for sub in s.root.walk():
                for pr in sub.props():
                    if TOK.search(pr.value):
                        nv = TOK.sub(lambda m: _shift(m.group(0), frm, to, count), pr.value)
                        if nv != pr.value:
                            n += len(TOK.findall(pr.value))
                            pr.value = nv
                            hit = True
            if hit:
                p._touch(sid)
        return {'replaced_props': n}
    if k == 'user_alarm':
        aid = p.user_alarm(op['device'], int(op['count']), int(op['comment_group']),
                           int(op.get('first_comment', 1)), op.get('alarm_id'))
        return {'alarm_id': aid}
    if k == 'comments_set':
        p.set_comments(op['group'], op['items'], op.get('replace', False))
        return {'group': int(op['group']), 'rows': len(p.comments(int(op['group'])))}
    if k == 'replace_text':
        old, new, n = txt(op['from']), txt(op['to']), 0
        for sid, _ in p.screens():
            if op.get('screens') and sid not in op['screens']:
                continue
            s = p.screen(sid)
            hit = False
            for sub in s.root.walk():
                for pr in sub.props():
                    if pr.key in ('String', 'UserName', 'Title') and old in pr.value:
                        pr.value = pr.value.replace(old, new)
                        n += 1
                        hit = True
            if hit:
                p._touch(sid)
        return {'replaced_texts': n}
    if k == 'set_raw':
        s = p.screen(op['screen'])
        s.doc = gs1.loads(op['gs1'].encode('utf-8').decode('latin1'))
        p._touch(s.id)
        return {'ok': True}
    raise ValueError(f'unknown op {k}')


def run(job):
    k = job['op']
    if k == 'codec':
        out = []
        for x in job['items']:
            try:
                if TOK.fullmatch(x):
                    out.append([x, gt3dev.decode(x)[0]])
                else:
                    out.append([x, gt3dev.encode(x, job.get('bits'))])
            except Exception as e:
                out.append([x, f'ERROR {e}'])
        return {'items': out}
    if k == 'validate':
        # GT Designer3's own loader (COM server): open + save-as GTX. 0x0/0x0 = GTD3 accepted the project.
        import shutil
        import tempfile
        from gtd3_com import GTD3
        src = os.path.abspath(job['path'])
        if edition_of(src) == 3:
            # GT Designer3 (GOT3000) ships no COM server: re-open the container and re-parse every source file
            p = Project.open(src)
            bad = {}
            for n in p.files:
                if n.upper().endswith(('.GS2', '.GS1')):
                    try:
                        gs1.loads(p.read(n))
                    except Exception as e:
                        bad[n] = str(e)
            return {'valid': not bad, 'parse_errors': bad, 'com': 'not available for GOT3000',
                    'note': 'structure check only: open the file in GT Designer3 (GOT3000) to confirm'}
        d = tempfile.mkdtemp(prefix='gt3val_')
        tmp = os.path.join(d, 'in.GTX')
        shutil.copyfile(src, tmp)
        g = GTD3()
        r = {'open': g.open(tmp)}
        if r['open'] == '0x0':
            r['save_as'] = g.save_as(d, 'out')
            r['close'] = g.close()
        r['valid'] = r['open'] == '0x0' and r.get('save_as') == '0x0'
        outp = os.path.join(d, 'out.GTX')
        if r['valid'] and os.path.exists(outp):
            # GTD3 silently drops what it does not understand: compare object classes per screen
            a, b = Project.open(tmp), Project.open(outp)
            sa, sb = dict(a.screens()), dict(b.screens())
            r['missing_screens'] = sorted(set(sa) - set(sb))
            drops = {}
            for sid in sa:
                if sid not in sb or (job.get('screens') and sid not in job['screens']):
                    continue
                ca, cb = _classes(a.screen(sid)), _classes(b.screen(sid))
                lost = {k: v - cb.get(k, 0) for k, v in ca.items() if v > cb.get(k, 0)}
                if lost:
                    drops[sid] = lost
            r['dropped'] = drops
            r['valid'] = not drops and not r['missing_screens']
        if r['valid'] and job.get('normalize') and os.path.exists(outp):
            shutil.copyfile(outp, job.get('out') or src)
            r['normalized'] = job.get('out') or src
        shutil.rmtree(d, ignore_errors=True)
        return r
    if k == 'parts':
        from gtx import parts
        from harvest import ASSETS
        pl = parts(job.get('filter', ''), 3 if job.get('got3000') else 2)
        r = {'parts': pl, 'assets': ASSETS}
        if not pl and not job.get('filter'):
            r['hint'] = 'no library parts yet: run gt3_harvest on folders with .GTX projects'
        return r
    if k == 'harvest':
        from harvest import harvest, harvest3
        gty = [x for x in job['paths'] if os.path.isdir(x) or x.upper().endswith('.GTY')]
        gtx = [x for x in job['paths'] if os.path.isdir(x) or x.upper().endswith('.GTX')]
        r = harvest(gtx) if gtx else {}
        if gty:     # separate worker run: GOT3000 needs GTD3_3000's zipmgr.dll
            import subprocess
            import tempfile
            with tempfile.TemporaryDirectory() as d:
                jf, of = os.path.join(d, 'j.json'), os.path.join(d, 'o.json')
                json.dump({'op': 'harvest3', 'paths': gty}, open(jf, 'w', encoding='utf-8'))
                subprocess.run([sys.executable, '-I', os.path.abspath(__file__), jf, of], timeout=1700)
                r.update(json.load(open(of, encoding='utf-8')))
        return r
    if k == 'harvest3':
        from harvest import harvest3
        return harvest3(job['paths'])
    p = Project.open(job['path'])
    if k == 'info':
        return _info(p)
    if k == 'read':
        s = p.screen(job['screen'])
        r = {'screen': s.id, 'title': untxt(s.root.get('Title', '')), 'size': s.root.get('SizeXY'),
             'background': s.root.get('Background')}
        if job.get('raw'):
            r['gs1'] = gs1.dumps(s.doc).decode('latin1').encode('latin1').decode('utf-8', 'replace')
        else:
            r['objects'] = s.describe()
        return r
    if k == 'comments':
        if job.get('group') is None:
            return {'groups': {g: len(p.comments(g)) for g in p.comment_groups()}}
        return {'group': job['group'], 'rows': {str(k): _rstrip(v) for k, v in p.comments(int(job['group'])).items()}}
    if k == 'settings':
        import settings as S
        return S.settings(p, job.get('reveal', False))
    if k == 'devices':
        return {'devices': _devices(p, job.get('screens'))}
    if k == 'edit':
        res = []
        for i, op in enumerate(job['ops']):
            try:
                res.append(_apply(p, dict(op)))
            except Exception as e:
                raise RuntimeError(f'op #{i} {op.get("op")}: {type(e).__name__}: {e}')
        touched = sorted(x for x in p.dirty if x not in ('PROJECT', 'COMMON') and not x.startswith('C-'))
        warn = {} if p.ed == 3 else {sid: w for sid in touched if sid in p._screens for w in [check_screen(p._screens[sid])] if w}
        if warn and not job.get('force'):
            return {'ok': False, 'error': 'schema check failed (pass force=true to write anyway)', 'schema': warn}
        out = job['out']
        p.save(out)
        return {'saved': out, 'results': res, 'recompile': touched, 'schema': warn}
    if k == 'check':
        if p.ed == 3:
            return {'schema': {}, 'note': 'schema was learned from GOT2000 projects; not applied to GOT3000'}
        return {'schema': {sid: w for sid, _ in p.screens() for w in [check_screen(p.screen(sid))] if w}}
    raise ValueError(f'unknown job {k}')


if __name__ == '__main__':
    try:
        res = run(json.load(open(sys.argv[1], encoding='utf-8')))
        res = {'ok': True, **res}
    except Exception as ex:
        res = {'ok': False, 'error': f'{type(ex).__name__}: {ex}', 'trace': traceback.format_exc()[-1500:]}
    with open(sys.argv[2], 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False)
