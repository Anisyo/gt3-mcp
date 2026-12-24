"""GT Designer3 GS1 device token <-> device name (MELSEC iQ-R channel).

GS1 token: '<code hex>.<bit address hex>[@<net>.<station>]/<size>'
  size: b = bit, i/u = 16-bit word, I = 32-bit word
  bit address = word address * 16 + bit  (bit devices: address itself)
Codes verified against SUGGEST.DB of 42 real projects (18 Dec 2026) and a 00-FF probe
read in the GTD3 editor (19 Dec 2026).
"""
import re

# code: (name, word?, hex address?)
CODES = {
    # system / GOT internal
    0x01: ('GB', False, False), 0x02: ('GD', True, False), 0x03: ('GS', True, False),
    0x0B: ('VGD', True, False),
    # bit devices
    0x10: ('X', False, True), 0x11: ('Y', False, True), 0x12: ('B', False, True),
    0x13: ('M', False, False), 0x14: ('L', False, False), 0x15: ('S', False, False),
    0x16: ('F', False, False), 0x17: ('TC', False, False), 0x18: ('TT', False, False),
    0x19: ('CC', False, False), 0x1A: ('CT', False, False), 0x1B: ('SC', False, False),
    0x1C: ('SS', False, False), 0x1D: ('SB', False, True), 0x1E: ('SM', False, False),
    0x1F: ('RX', False, True), 0x20: ('RY', False, True), 0x21: ('LB', False, True),
    0x22: ('LTC', False, False), 0x23: ('LTT', False, False), 0x24: ('LCC', False, False),
    0x25: ('LCT', False, False), 0x26: ('LSC', False, False), 0x27: ('LSS', False, False),
    0x28: ('SAX', False, True), 0x29: ('SAY', False, True), 0x2A: ('SAB', False, True),
    0x2B: ('SAM', False, False), 0x2C: ('SACC', False, False), 0x2D: ('SACT', False, False),
    0x2E: ('SASM', False, False), 0x2F: ('SATC', False, False), 0x30: ('SATT', False, False),
    0x31: ('SASC', False, False), 0x32: ('SASS', False, False), 0x33: ('BL', False, False),
    # word devices
    0x80: ('TN', True, False), 0x81: ('CN', True, False), 0x82: ('SN', True, False),
    0x83: ('D', True, False), 0x84: ('SD', True, False), 0x85: ('W', True, True),
    0x86: ('SW', True, True), 0x87: ('R', True, False), 0x89: ('ZR', True, False),
    0x8A: ('Z', True, False), 0x93: ('Ww', True, True), 0x94: ('Wr', True, True),
    0x95: ('LW', True, True),
    0x9B: ('U3E0\\G', True, False), 0x9C: ('U3E1\\G', True, False),
    0x9D: ('U3E2\\G', True, False), 0x9E: ('U3E3\\G', True, False),
    0xA6: ('SACN', True, False), 0xA7: ('SAD', True, False), 0xA8: ('SASD', True, False),
    0xA9: ('SAW', True, True), 0xAA: ('SATN', True, False), 0xAB: ('SASN', True, False),
    0xE2: ('RD', True, False),
}
# Seen in GTD3 but address format not modelled yet: 34 BL\S, 50 IOST, 51 CMD, 88 ER (file
# register block), 8D U\G (any module), 9A #, DE-E1 U3En\HG(?). Probe GTX 19 Dec 2026.
BY_NAME = {v[0]: k for k, v in CODES.items()}
BY_UP = {k.upper(): v for k, v in BY_NAME.items()}
TOKEN = re.compile(r'^([0-9A-F]+)\.([0-9A-F]+)(?:@([0-9A-F]+)\.([0-9A-F]+))?/([biuIF])(2?)$')
# GOT3000 (GT Designer3 GOT3000, verified on a real GT37 project 24 Dec 2026): PLC device code + 0x8000
# (M 8013, D 8083), GOT devices + 0x100 (GB 101, GD 102, VGD 10B); word devices carry a '2' after the
# size letter (D100 = '8083.640/i2', D100.b3 = '8083.643/b2'); 'F' = real.
G3_GOT = {0x01: 0x101, 0x02: 0x102, 0x0B: 0x10B}
_NAMES = '|'.join(re.escape(n) for n in sorted(BY_NAME, key=len, reverse=True))
NAME = re.compile(r'^(?:(\d+)-(\d+)\s+)?(' + _NAMES + r')([0-9A-F]+)(?:\.b?(\d+))?$', re.I)


def decode(tok):
    """'83.1B580@1.5/I' -> ('1-5 D7000', 32); '13.1F4/b' -> ('M500', 1)"""
    m = TOKEN.match(tok)
    if not m:
        raise ValueError(f'not a device token: {tok}')
    code, addr, net, st, size = int(m[1], 16), int(m[2], 16), m[3], m[4], m[5]
    if code & 0x8000:
        code &= 0x7FFF
    elif code in G3_GOT.values():
        code &= 0xFF
    elif code == 0:
        return None, 0          # '0.0/u' = device not set
    if code not in CODES:
        raise KeyError(f'unknown device code 0x{code:X} in {tok}')
    name, word, hexa = CODES[code]
    if word:
        w, bit = divmod(addr, 16)
        s = name + (f'{w:X}' if hexa else str(w))
        if size == 'b':
            s += f'.b{bit}'
        elif bit:
            raise ValueError(f'word token with bit offset: {tok}')
    else:
        s = name + (f'{addr:X}' if hexa else str(addr))
    if net is not None:
        s = f'{int(net, 16)}-{int(st, 16)} {s}'
    return s, {'b': 1, 'i': 16, 'u': 16, 'I': 32, 'F': 32}[size]


def encode(dev, size=None, signed=True, ed=2):
    """'D7000' -> '83.1B580/i'; '1-5 D7000',32 -> '83.1B580@1.5/I'; 'D4500.b0' -> '83.11940/b'; 'M500' -> '13.1F4/b'"""
    m = NAME.match(dev.strip())
    if not m:
        raise ValueError(f'bad device name: {dev}')
    net, st, name, num, bit = m.groups()
    name = name.upper()
    if name not in BY_UP:
        raise KeyError(f'device type not in table yet: {name}')
    code = BY_UP[name]
    _, word, hexa = CODES[code]
    a = int(num, 16 if hexa else 10)
    if word:
        addr = a * 16 + (int(bit) if bit is not None else 0)
        t = 'b' if bit is not None else {None: 'i', 16: 'i', 32: 'I'}[size]
        if t == 'i' and not signed:
            t = 'u'
    else:
        if bit is not None:
            raise ValueError(f'bit of a bit device: {dev}')
        addr, t = a, 'b'
    at = f'@{int(net):X}.{int(st):X}' if net else ''
    if ed == 3:
        if code >= 0x10:
            code |= 0x8000
        elif code in G3_GOT:
            code = G3_GOT[code]
        else:
            raise KeyError(f'GOT3000 code for {name} not verified yet')
        if word:
            t += '2'
    return f'{code:X}.{addr:X}{at}/{t}'
