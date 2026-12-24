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


def _gtx_files(paths):
    for p in paths:
        if os.path.isdir(p):
            yield from glob.glob(os.path.join(p, '**', '*.GTX'), recursive=True)
        elif p.upper().endswith('.GTX') and os.path.exists(p):
            yield p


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
