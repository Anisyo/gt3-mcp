"""Collect library part images (lamps, switches, keys ...) and the bar-meter template from .GTX projects
on this PC into the local asset folder. Nothing from Mitsubishi's libraries ships with gt3-mcp:
each PC harvests from the projects it already has.

Asset folder: %GT3MCP_ASSETS% or %LOCALAPPDATA%\\gt3-mcp\\assets   (lib/index.json + PNGs, meter/)
"""
import glob
import hashlib
import json
import os

import gs1

ASSETS = os.environ.get('GT3MCP_ASSETS') or os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'gt3-mcp', 'assets')
METER_TITLE = 'Bar Meter Vivid 1 : Meter01_B'


def _gtx_files(paths, ext='.GTX'):
    for p in paths:
        if os.path.isdir(p):
            yield from glob.glob(os.path.join(p, '**', '*' + ext), recursive=True)
        elif p.upper().endswith(ext) and os.path.exists(p):
            yield p


def harvest3(paths, out=ASSETS, limit=500):
    """GOT3000 library frames (vector GOTVectorImage / PNG, with UiLibId) from .GTY projects -> lib3/"""
    from gtx import Project, untxt
    d = os.path.join(out, 'lib3')
    os.makedirs(d, exist_ok=True)
    ip_ = os.path.join(d, 'index.json')
    idx = json.load(open(ip_, encoding='utf-8')) if os.path.exists(ip_) else {}
    before, scanned, errors = len(idx), 0, []
    for f in list(_gtx_files(paths, '.GTY'))[:limit]:
        try:
            p = Project.open(f)
        except Exception as e:
            errors.append(f'{f}: {e}')
            continue
        scanned += 1
        for e in p.entries():
            ip = e.get('ImagePath')
            if not ip or ip not in p.files:
                continue
            blob = p.read(ip)
            doc = gs1.loads(p.read(e.get('Path')))
            for n in doc.root.walk():
                if n.name == 'GraphicalMeter' and not os.path.exists(os.path.join(d, 'meter.gs2')):
                    m = gs1.loads(gs1.dumps(gs1.Doc(doc.header, n, ''))).root
                    ok = True
                    for sub in m.walk():
                        v = sub.get('ImageFilePos')
                        if v:
                            off, ln, _ = (int(x) for x in v.split(','))
                            data = blob[off:off + ln]
                            if len(data) != ln:
                                ok = False
                                break
                            nm = hashlib.md5(data).hexdigest()[:12] + '.bin'
                            open(os.path.join(d, nm), 'wb').write(data)
                            sub.set('ImageFilePos', '@' + nm)
                    if ok:
                        for k in ('ObjectCommon',):
                            m.items = [it for it in m.items if not (isinstance(it, gs1.Node) and it.name == k)]
                        open(os.path.join(d, 'meter.gs2'), 'wb').write(gs1.dumps(gs1.Doc(doc.header, m, '')))
                    continue
                if n.name != 'ObjectFrame' or not n.get('Title') or not n.get('UiLibId'):
                    continue
                imgs = n.children(kind='class')
                if len(imgs) != 1 or imgs[0].name not in ('GOTVectorImage', 'PngImage') \
                        or not imgs[0].get('ImageFilePos'):
                    continue
                title = untxt(n.get('Title'))
                if title in idx:
                    continue
                off, ln, _ = (int(x) for x in imgs[0].get('ImageFilePos').split(','))
                data = blob[off:off + ln]
                if len(data) != ln:
                    continue
                h = hashlib.md5(data).hexdigest()[:12] + ('.png' if imgs[0].name == 'PngImage' else '.vec')
                open(os.path.join(d, h), 'wb').write(data)
                meta = {k: n.get(k) for k in ('UiLibId', 'ResizeFrameType', 'OriginalFrameWidth',
                                              'ResizeFrameWidth') if n.get(k) is not None}
                meta.update({'cls': imgs[0].name, 'region': imgs[0].get('Region'), 'file': h})
                if imgs[0].get('ParamColor'):
                    meta['ParamColor'] = imgs[0].get('ParamColor')
                idx[title] = meta
    json.dump(idx, open(ip_, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return {'got3000_meter_template': os.path.exists(os.path.join(d, 'meter.gs2')),
            'got3000_parts_total': len(idx), 'got3000_parts_new': len(idx) - before, 'gty_scanned': scanned,
            'gty_errors': errors[:10]}


def harvest(paths, out=ASSETS, limit=500):
    from gtx import Project, untxt
    lib_dir, met_dir = os.path.join(out, 'lib'), os.path.join(out, 'meter')
    os.makedirs(lib_dir, exist_ok=True)
    os.makedirs(met_dir, exist_ok=True)
    idx_path = os.path.join(lib_dir, 'index.json')
    idx = json.load(open(idx_path, encoding='utf-8')) if os.path.exists(idx_path) else {}
    before = len(idx)
    have_meter = os.path.exists(os.path.join(met_dir, 'bar_meter.gs1'))
    scanned, errors = 0, []
    for f in list(_gtx_files(paths))[:limit]:
        try:
            p = Project.open(f)
        except Exception as e:
            errors.append(f'{f}: {e}')
            continue
        scanned += 1
        for e in p.entries():
            ip = e.get('ImagePath')
            if not ip or ip not in p.files:
                continue
            blob = p.read(ip)
            doc = gs1.loads(p.read(e.get('Path')))
            for n in doc.root.walk():
                if n.name == 'ObjectFrame' and n.get('Title'):
                    imgs = n.children(kind='class')
                    if len(imgs) != 1 or imgs[0].name != 'PngImage' or not imgs[0].get('ImageFilePos'):
                        continue
                    title = untxt(n.get('Title'))
                    if title in idx:
                        continue
                    off, ln, _ = (int(x) for x in imgs[0].get('ImageFilePos').split(','))
                    data = blob[off:off + ln]
                    if not data.startswith(b'\x89PNG'):
                        continue
                    h = hashlib.md5(data).hexdigest()[:12] + '.png'
                    open(os.path.join(lib_dir, h), 'wb').write(data)
                    meta = {k: n.get(k) for k in ('ExLibFolderNo', 'Id', 'ResizeFrameType', 'OriginalFrameWidth',
                                                  'ResizeFrameWidth') if n.get(k) is not None}
                    meta['region'] = imgs[0].get('Region')
                    meta['file'] = h
                    idx[title] = meta
                elif n.name == 'GraphicalMeter' and not have_meter:
                    fr = n.find('ObjectFrame')
                    if not fr or untxt(fr[0].get('Title', '')) != METER_TITLE:
                        continue
                    m = gs1.loads(gs1.dumps(gs1.Doc(doc.header, n, ''))).root
                    ok = True
                    for sub in m.walk():
                        v = sub.get('ImageFilePos')
                        if v:
                            off, ln, _ = (int(x) for x in v.split(','))
                            data = blob[off:off + ln]
                            if not data.startswith(b'\x89PNG'):
                                ok = False
                                break
                            name = f'{hashlib.md5(data).hexdigest()[:12]}.png'
                            open(os.path.join(met_dir, name), 'wb').write(data)
                            sub.set('ImageFilePos', '@' + name)
                    if ok:
                        gsp = m.find('GraphSpec')
                        if gsp:
                            gsp[0].set('Preset', '-1')
                        open(os.path.join(met_dir, 'bar_meter.gs1'), 'wb').write(
                            gs1.dumps(gs1.Doc(doc.header, m, '')))
                        have_meter = True
    json.dump(idx, open(idx_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return {'assets': out, 'projects_scanned': scanned, 'parts_total': len(idx), 'parts_new': len(idx) - before,
            'meter_template': have_meter, 'errors': errors[:10]}
