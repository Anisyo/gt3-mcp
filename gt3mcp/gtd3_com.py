"""Minimal GT Designer3 COM (GTD3COMServer.dll, in-process, 32-bit) helper."""
import ctypes, os
from ctypes import POINTER, byref, c_long, c_short, c_void_p
ole32 = ctypes.oledll.ole32; oleaut = ctypes.windll.oleaut32
oleaut.SysAllocString.restype = c_void_p; oleaut.SysAllocString.argtypes = [ctypes.c_wchar_p]
class GUID(ctypes.Structure):
    _fields_ = [('d1', ctypes.c_ulong), ('d2', ctypes.c_ushort), ('d3', ctypes.c_ushort), ('d4', ctypes.c_ubyte * 8)]
def guid(s):
    g = GUID(); ole32.CLSIDFromString(ctypes.c_wchar_p(s), byref(g)); return g
def b(s): return c_void_p(oleaut.SysAllocString(s))
APP = r'C:\Program Files (x86)\MELSOFT\GTD3_2000\App'
HR = ctypes.HRESULT

def sa_longs(psa):
    n = c_long(); lo = c_long(); hi = c_long()
    oleaut.SafeArrayGetLBound(psa, 1, byref(lo)); oleaut.SafeArrayGetUBound(psa, 1, byref(hi))
    vt = ctypes.c_ushort(); oleaut.SafeArrayGetVartype(psa, byref(vt))
    data = c_void_p(); oleaut.SafeArrayAccessData(psa, byref(data))
    cnt = hi.value - lo.value + 1
    if vt.value in (3, 19): arr = ctypes.cast(data, POINTER(c_long))[:cnt]
    elif vt.value in (2, 18): arr = ctypes.cast(data, POINTER(ctypes.c_short))[:cnt]
    else: arr = (vt.value, cnt)
    oleaut.SafeArrayUnaccessData(psa)
    return arr

class GTD3:
    def __init__(self):
        ole32.CoInitialize(None)
        os.add_dll_directory(APP); os.chdir(APP)
        dll = ctypes.WinDLL(os.path.join(APP, 'GTD3COMServer.dll'))
        cf = c_void_p(); self.p = c_void_p()
        dll.DllGetClassObject(byref(guid('{9CBA0B3A-997C-420F-B520-E1276839EAAF}')), byref(guid('{00000001-0000-0000-C000-000000000046}')), byref(cf))
        cvt = ctypes.cast(ctypes.cast(cf, POINTER(c_void_p))[0], POINTER(c_void_p))
        ctypes.WINFUNCTYPE(HR, c_void_p, c_void_p, c_void_p, c_void_p)(cvt[3])(cf, None, byref(guid('{9109D484-81D1-4E90-A342-E9B4957F91E0}')), byref(self.p))
        self.vt = ctypes.cast(ctypes.cast(self.p, POINTER(c_void_p))[0], POINTER(c_void_p))
        self.cid = c_void_p()
    def call(self, i, at, *a):
        return ctypes.WINFUNCTYPE(HR, c_void_p, *at)(self.vt[i])(self.p, *a)
    def rc(self, r): return hex(r.value & 0xffffffff)
    def open(self, path):
        r = c_long(); self.call(3, [c_void_p, c_short, POINTER(c_void_p), POINTER(c_long)], b(path), 300, byref(self.cid), byref(r)); return self.rc(r)
    def save(self):
        r = c_long(); self.call(5, [POINTER(c_void_p), POINTER(c_long)], byref(self.cid), byref(r)); return self.rc(r)
    def save_as(self, folder, name):
        r = c_long(); self.call(6, [POINTER(c_void_p), c_void_p, c_void_p, POINTER(c_long)], byref(self.cid), b(folder), b(name), byref(r)); return self.rc(r)
    def close(self):
        r = c_long(); self.call(9, [POINTER(c_void_p), POINTER(c_long)], byref(self.cid), byref(r)); return self.rc(r)
    def comment_groups(self):
        sa = c_void_p(); n = c_long(); r = c_long()
        self.call(10, [POINTER(c_void_p), POINTER(c_void_p), POINTER(c_long), POINTER(c_long)], byref(self.cid), byref(sa), byref(n), byref(r))
        return self.rc(r), n.value, (sa_longs(sa) if sa.value else [])
    def export_cg(self, g, path, fmt, ftype):
        r = c_long(); self.call(15, [POINTER(c_void_p), c_long, c_void_p, c_long, c_long, POINTER(c_long)], byref(self.cid), g, b(path), fmt, ftype, byref(r)); return self.rc(r)
    def import_cg(self, g, path, mode):
        r = c_long(); self.call(16, [POINTER(c_void_p), c_long, c_void_p, c_long, POINTER(c_long)], byref(self.cid), g, b(path), mode, byref(r)); return self.rc(r)
    def add_cg(self, g):
        r = c_long(); self.call(13, [POINTER(c_void_p), c_long, POINTER(c_long)], byref(self.cid), g, byref(r)); return self.rc(r)
    def remove_cg(self, g):
        r = c_long(); self.call(14, [POINTER(c_void_p), c_long, POINTER(c_long)], byref(self.cid), g, byref(r)); return self.rc(r)
    def label_groups(self):
        sa = c_void_p(); n = c_long(); r = c_long()
        self.call(27, [POINTER(c_void_p), POINTER(c_void_p), POINTER(c_long), POINTER(c_long)], byref(self.cid), byref(sa), byref(n), byref(r))
        return self.rc(r), n.value, (sa_longs(sa) if sa.value else [])
