import ctypes, os
from ctypes import c_void_p, c_bool, c_wchar_p, c_int
APP=os.environ.get("GT3MCP_GTD3_APP", r"C:\Program Files (x86)\MELSOFT\GTD3_2000\App")
os.add_dll_directory(APP)
z=ctypes.CDLL(os.path.join(APP,'zipmgr.dll'))
k32=ctypes.windll.kernel32; k32.VirtualAlloc.restype=c_void_p
k32.VirtualAlloc.argtypes=[c_void_p,ctypes.c_size_t,ctypes.c_ulong,ctypes.c_ulong]
_thunks=[]
def thiscall(name, res, *args):
    addr=ctypes.cast(getattr(z,name),c_void_p).value
    code=bytes([0x58,0x59,0x50,0xB8])+addr.to_bytes(4,'little')+bytes([0xFF,0xE0])
    mem=k32.VirtualAlloc(None,64,0x3000,0x40); ctypes.memmove(mem,code,len(code)); _thunks.append(mem)
    return ctypes.WINFUNCTYPE(res,c_void_p,*args)(mem)
getattr(z,'?InitZipMgr@zipmgr@@YA_NXZ')()
_ctor=thiscall('??0ZipFileIO@zipmgr@@QAE@XZ',c_void_p)
load=thiscall('?Load@ZipFileIO@zipmgr@@QAE_NPB_W@Z',c_bool,c_wchar_p)
err=thiscall('?LastZlibError@ZipFileIO@zipmgr@@QBEHXZ',c_int)
w32=thiscall('?LastWin32Error@ZipFileIO@zipmgr@@QBEKXZ',ctypes.c_ulong)
_lst=thiscall('?List@ZipFileIO@zipmgr@@QAE_NAAV?$vector@V?$basic_string@_WU?$char_traits@_W@std@@V?$allocator@_W@2@@std@@V?$allocator@V?$basic_string@_WU?$char_traits@_W@std@@V?$allocator@_W@2@@std@@@2@@std@@@Z',c_bool,c_void_p)
_exb=thiscall('?ExtractBuf@ZipFileIO@zipmgr@@QAE_NAAV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@PB_W@Z',c_bool,c_void_p,c_wchar_p)
addbuf=thiscall('?AddBuf@ZipFileIO@zipmgr@@QAE_NPBXIPB_WK@Z',c_bool,c_void_p,ctypes.c_uint,c_wchar_p,ctypes.c_ulong)
saveas=thiscall('?SaveAs@ZipFileIO@zipmgr@@QAE_NPB_WW4save_mode_e@2@@Z',c_bool,c_wchar_p,c_int)
_keep=[]
def new_zio():
    b=ctypes.create_string_buffer(0x4000); _keep.append(b); _ctor(ctypes.addressof(b)); return ctypes.addressof(b)
def names(o):
    vec=(ctypes.c_uint32*3)(); _lst(o,ctypes.addressof(vec)); r=[]; p=vec[0]
    while p<vec[1]:
        size=ctypes.c_uint32.from_address(p+16).value; cap=ctypes.c_uint32.from_address(p+20).value
        a=ctypes.c_uint32.from_address(p).value if cap>=8 else p
        r.append(ctypes.wstring_at(a,size)); p+=24
    return r
def extract(o,n):
    sb=(ctypes.c_uint32*6)(0,0,0,0,0,15); a=ctypes.addressof(sb)
    if not _exb(o,a,n): raise RuntimeError(f'extract {n} {err(o)} {w32(o)}')
    size=ctypes.c_uint32.from_address(a+16).value; cap=ctypes.c_uint32.from_address(a+20).value
    return ctypes.string_at(ctypes.c_uint32.from_address(a).value if cap>=16 else a, size)
