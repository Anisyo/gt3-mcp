"""gt3-mcp: MCP server for Mitsubishi GT Designer3 (GOT2000) projects (.GTX) - read and draw screens
without driving the GUI. All .GTX I/O runs in a 32-bit worker (GT Designer3's zipmgr.dll / COM server).
"""
import json
import os
import shutil
import subprocess
import tempfile

from mcp.server.mcpserver import MCPServer

mcp = MCPServer('gt3')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'worker.py')


def python32():
    p = os.environ.get('GT3MCP_PY32') or os.path.join(ROOT, '.venv32', 'Scripts', 'python.exe')
    if not os.path.exists(p):
        raise RuntimeError(f'32-bit Python not found: {p} (set GT3MCP_PY32)')
    return p


def _job(job, timeout=300):
    with tempfile.TemporaryDirectory(prefix='gt3_') as d:
        jf, of = os.path.join(d, 'job.json'), os.path.join(d, 'out.json')
        json.dump(job, open(jf, 'w', encoding='utf-8'), ensure_ascii=False)
        r = subprocess.run([python32(), '-I', WORKER, jf, of], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        try:
            res = json.load(open(of, encoding='utf-8'))
        except (OSError, ValueError):
            return {'ok': False, 'error': f'worker exit {r.returncode}: {r.stderr.decode(errors="replace")[-800:]}'}
    return res


def _abs(path):
    p = os.path.abspath(path)
    if not os.path.exists(p):
        raise FileNotFoundError(p)
    return p


def _out(path, out):
    """default output = <name>_gt3.GTX next to the source; never silently overwrite the source"""
    if out:
        return os.path.abspath(out)
    b, e = os.path.splitext(path)
    return b + '_gt3' + e


def _locked(path):
    try:
        with open(path, 'r+b'):
            return False
    except OSError:
        return True


# ------------------------------------------------------------------ read
@mcp.tool()
def gt3_info(path: str) -> dict:
    """Project summary: GOT type id, PLC id, base screen size, GTD3 version, screen list (id + title),
    user alarms (id, devices, comment group) and comment groups."""
    return _job({'op': 'info', 'path': _abs(path)})


@mcp.tool()
def gt3_screen_read(path: str, screen: str, raw: bool = False) -> dict:
    """Objects on one screen ('B-1', 'W-1000'): type, ObjectID, region, devices (decoded names), texts,
    screen-change target. raw=True returns the screen's GS1 source text instead (for exact edits)."""
    return _job({'op': 'read', 'path': _abs(path), 'screen': screen, 'raw': raw})


@mcp.tool()
def gt3_comments(path: str, group: int | None = None) -> dict:
    """Comment groups: without group -> {group: row count}; with group -> {No.: [col1..col4]}.
    Edit them with gt3_edit op comments_set."""
    return _job({'op': 'comments', 'path': _abs(path), 'group': group})


@mcp.tool()
def gt3_devices(path: str, screens: list[str] | None = None) -> dict:
    """Cross-reference of every PLC/GOT device used on the screens: [screen, objectID, object type, property, device]."""
    return _job({'op': 'devices', 'path': _abs(path), 'screens': screens})


@mcp.tool()
def gt3_device_codec(items: list[str], bits32: bool = False) -> dict:
    """Convert device names <-> GTD3 GS1 tokens. 'D100' -> '83.640/i', '1-5 D7000' (net 1 station 5),
    'D4500.b3' (word bit), 'M500'; tokens like '13.1F4/b' decode back to names. bits32 -> 32-bit word token."""
    return _job({'op': 'codec', 'items': items, 'bits': 32 if bits32 else None})


# ------------------------------------------------------------------ write
@mcp.tool()
def gt3_edit(path: str, ops: list[dict], out: str | None = None, validate: bool = True, force: bool = False) -> dict:
    """Edit screens and write a new .GTX (default <name>_gt3.GTX; out=path to choose; out==path overwrites).
    ops run in order, one save at the end. Each op is a dict with "op":

      {"op":"new_screen","kind":"B"|"W","no":8,"title":"..","size":"800,480"?,"background":"#FFFF"?,"clone":"B-4"?}
        (clone + replace_device with "screens":["B-9"] = make a copy of a screen for another machine/device range)
      {"op":"delete_screen","screen":"B-8"}      {"op":"set_title","screen":"B-8","title":".."}
      {"op":"add","screen":"B-8","type":T, ...args}   T and its args (coords in px, x1,y1,x2,y2):
        text          s,x,y,size=16,color,bold,width,height        (Thai/UTF-8 ok, \\n = new line)
        rect          x1,y1,x2,y2,fill,line,corner
        line          x1,y1,x2,y2,color
        lamp          device,x1,y1,x2,y2,label,on='green',off='darkgrey',text_color,size,frame,name,
                      shape='rect'|'default'(GTD3 oval)
        bar           device,x1,y1,x2,y2,max=100,min=0,color,horizontal=True,bits32,name
        status_text   device,off_text,on_text,x1,y1,x2,y2,size=20,off_color,on_color,name   (text by bit)
        circle        x1,y1,x2,y2,fill,line
        clock         x1,y1,x2,y2,kind='time'|'date',size=24,color
        ascii         device,x1,y1,x2,y2,chars=16,size=24,color,input=False   (string display/input)
        comment       device,group,x1,y1,x2,y2,size,color    (shows comment No. = word value)
        alarm_line    device,count,group,x1,y1,x2,y2,bg      (simple alarm: bits -> comments 1..count)
        switch_window window_no,x1,y1,x2,y2,label,slot=1|2  (open popup window; window_no=0 closes)
        switch_bit    device(or list),x1,y1,x2,y2,mode=set|reset|alt|momentary,label,color,on_color,
                      text_color,size,lamp(device for ON display),name
        switch_word   device,value,x1,y1,x2,y2,label,color,text_color,size,bits32,name
        switch_screen screen_no,x1,y1,x2,y2,label,color,text_color,size,name
        number / number_input  device,x1,y1,x2,y2,fmt=dec|udec|hex|bin|oct|real,digits=5,decimals=2,
                      size=24,color,bits32,name
        image         src,x1,y1,x2?,y2?     PNG/JPEG file path or library part title (gt3_parts); coords
                      inclusive; default = native size; PNG scales, JPEG always native size
        image_lamp    device,off_img,on_img,x1,y1,x2,y2,label,text_color,size,name
                      bit lamp drawn with 2 images/library parts (e.g. 'Smart Lamp Figure B1 : L_02_0_R'
                      / '... L_02_1_R')
        polygon       points=[[x,y],..],fill,line            polyline  points,color
        table         x1,y1,x2,y2,rows=4,cols=3,line,width   (grid lines only)
        meter         device,x,y,max=100,min=0,warn_high,warn_low,bits32,name  (bar meter 298x95)
        alarm_table   alarm_id,x1,y1,x2,y2,rows=8,title_color,text_color,line,
                      columns=['occurred','comment','checked','restored'],windows_font=True(Thai ok)
                      alarm history table; alarm_id from op user_alarm (or gt3_info user_alarms)
        (pass positional args as "args":[...] or by name; colors: name, '#RGB565' or [r,g,b])
      {"op":"user_alarm","device":"M700","count":16,"comment_group":5,"first_comment":1}
        project alarm observation: bit i of the range -> comment first_comment+i; returns alarm_id
      {"op":"add_raw","screen":"B-8","gs1":"class Text {\\n\\t..."}   raw GS1 object (ObjectID renumbered)
      {"op":"remove","screen":"B-8","id":10012}
      {"op":"move","screen":"B-8","id":10012,"dx":10,"dy":0}
      {"op":"set","screen":"B-8","id":10012,"prop":"MonitorDevice","value":"D200","device":true,
        "path":"DisplayCase"?,"index":0?,"text":false?}            set/delete (value null) one property
      {"op":"replace_device","from":"D100","to":"D2100","count":50,"screens":[..]?}  shift a device range
      {"op":"comments_set","group":5,"items":{"1":"EMERGENCY","2":["Air low","","","M501"]},"replace":false}
        create/edit a comment group (text or [col1..col4]; null deletes a row)
      {"op":"replace_text","from":"เครื่อง 1","to":"เครื่อง 2","screens":[..]?}  in labels/texts
      {"op":"set_raw","screen":"B-8","gs1":"<whole screen GS1>"}

    Compiled data (A20) of every touched screen is dropped; GT Designer3 rebuilds it on the next
    conversion (Simulator Activate or Write to GOT, then Save).
    Every touched screen is checked against a schema learned from 42 real projects (unknown
    class / property = refused unless force=True). validate=True also loads the result in
    GT Designer3's COM loader (project-level check; it does not parse screen content)."""
    src = _abs(path)
    dst = _out(src, out)
    if os.path.exists(dst) and _locked(dst):
        return {'ok': False, 'error': f'{dst} is open in another program (close it in GT Designer3 first)'}
    tmp = dst + '.tmp.GTX'
    res = _job({'op': 'edit', 'path': src, 'ops': ops, 'out': tmp, 'force': force})
    if not res.get('ok'):
        if os.path.exists(tmp):
            os.remove(tmp)
        return res
    if validate:
        v = _job({'op': 'validate', 'path': tmp, 'screens': res.get('recompile')})
        res['validate'] = v
        if not v.get('valid'):
            res['ok'] = False
            res['error'] = 'GT Designer3 rejected the result; nothing written (see validate)'
            os.remove(tmp)
            return res
    if os.path.exists(dst) and os.path.normcase(dst) == os.path.normcase(src):
        shutil.copyfile(src, src + '.bak')
        res['backup'] = src + '.bak'
    os.replace(tmp, dst)
    res['saved'] = dst
    return res


@mcp.tool()
def gt3_parts(filter: str = '') -> dict:
    """Library part titles usable as images in gt3_edit image / image_lamp (lamps, switches, keys, tabs
    from the GTD3 libraries). Off/on pairs differ in _0_/_1_. Empty until gt3_harvest has run on this PC."""
    return _job({'op': 'parts', 'filter': filter})


@mcp.tool()
def gt3_harvest(paths: list[str]) -> dict:
    """Collect library part images and the bar-meter template from .GTX projects already on this PC
    (folders are searched recursively, max 500 files) into %LOCALAPPDATA%\\gt3-mcp\\assets.
    Needed once per PC before image_lamp with library titles / meter. Re-run to add more parts."""
    return _job({'op': 'harvest', 'paths': [_abs(p) for p in paths]}, timeout=1800)


@mcp.tool()
def gt3_check(path: str) -> dict:
    """Schema-check every screen (unknown classes / properties versus 42 real projects). Empty = clean."""
    return _job({'op': 'check', 'path': _abs(path)})


@mcp.tool()
def gt3_validate(path: str, normalize: bool = False, out: str | None = None) -> dict:
    """Open the .GTX with GT Designer3's COM loader and save-as to a temp copy (no GUI).
    valid=True means GTD3 accepts it and kept every object (dropped = objects GTD3 discarded). normalize=True writes GTD3's re-saved file (fills screen
    Profile caches) to out (default: over path)."""
    p = _abs(path)
    return _job({'op': 'validate', 'path': p, 'normalize': normalize, 'out': os.path.abspath(out) if out else None})


def main():
    mcp.run()


if __name__ == '__main__':
    main()
