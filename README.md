# gt3-mcp

MCP server for Mitsubishi GT Designer3 (GOT2000) `.GTX` projects. It reads and draws screens without driving the GUI.

## How it works
- A `.GTX` file is an encrypted zip. GTD3's own `zipmgr.dll` (32-bit) decrypts and re-encrypts it, using `.venv32` + `gtx_zip.py`.
- Each screen is plain text: `SRC-B-n.GS1` / `SRC-W-n.GS1`. The `gs1.py` parser round-trips it byte-exact (4287/4287 files).
- The screen list is `ScreenEntry` in `SRC-PROJECT.GS1`.
- Compiled screens are `BAS/WIN*.A20`. On save, the A20 of every edited screen is dropped and the screen is added to `Trans.ini [Edit]`. GTD3 recompiles it on the next conversion (Simulator Activate or Write to GOT, then Save). Verified 18 Dec for new B, cloned B and new W screens.
- `gt3dev.py` maps device names to tokens, e.g. `D100` ↔ `83.640/i` and `1-5 D7000` ↔ `83.1B580@1.5/i`. About 75 device types (00–FF probed in the GTD3 editor, 19 Dec). In GOT, timer contact = `TT`, coil = `TC`, current value = `TN`; counters use `CT`/`CC`/`CN`.
- Images sit in `SRC-<screen>.BIN` (PNG/JPEG bytes back to back, 4-byte aligned). Objects point at them with `ImageFilePos = "offset,length,index"`. Coordinates are inclusive: a 161×49 image has Region `0,0,160,48`.
- User alarms are `UserAlarm` entries in `SRC-COMMON.GS1`. Editing them sets `Trans.ini [Edit] Common=1`.
- Edits are checked against `schema.json`, the classes and properties seen in 42 real projects. COM validation only checks the project; it does not parse screen content.

## Tools
| Tool | What it does |
|---|---|
| `gt3_info` | Project summary, screen list, user alarms, comment groups |
| `gt3_screen_read` | One screen's objects (raw=True returns the GS1 source) |
| `gt3_settings` | Project settings: GOT type/IP, PLC connection, security levels, logging, recipes, project scripts |
| `gt3_devices` | Device cross-reference |
| `gt3_device_codec` | Convert device name ↔ token |
| `gt3_edit` | new/delete/clone screen (B or W), add text/rect/line/lamp (rect or default)/switch_bit/switch_word/switch_screen/number/number_input/bar/status_text/circle/clock/ascii/comment/alarm_line/switch_window/image/image_lamp/polygon/polyline/table/meter/alarm_table, user_alarm, comments_set, project settings (plc, got_ip, security, logging_add/remove, recipe_add, script_add/remove), add_raw, remove, move, set, replace_device, replace_text, set_raw. Writes `<name>_gt3.GTX` unless `out` is given. |
| `gt3_parts` | Library part titles harvested on this PC, for image / image_lamp |
| `gt3_harvest` | Collect library part images + meter template from .GTX projects on this PC |
| `gt3_comments` | Comment groups (list / read rows) |
| `gt3_check` | Schema check |
| `gt3_validate` | GTD3 COM load and save-as |

## Install
Copy the folder to the PC and double-click `install.cmd` (options: `-HarvestFrom <folder with .GTX projects>`, `-NoRegister`, `-Uninstall`). It installs uv plus Python 3.12 64-bit and 32-bit, builds `.venv` and `.venv32`, runs a self-test and registers `gt3` in Claude Code (user scope). Then restart Claude Code.
Requires GT Designer3 1.3xx at `C:\Program Files (x86)\MELSOFT\GTD3_2000\App`.

## Comment groups
`CommentEntry` in SRC-PROJECT + `SRC-C-n.GS1`; compiled `CMTGRnnn.A20`; Trans.ini `ExComment=`. Thai text is fine in GTD3 (only the COM CSV export drops it).

## Library parts, meter
- No Mitsubishi library images ship with gt3-mcp. Each PC collects them from the .GTX projects it already has: `gt3_harvest(["D:\\Projects"])` or `install.cmd -HarvestFrom D:\Projects`. They go to `%LOCALAPPDATA%\gt3-mcp\assets` (`lib/index.json`: title → library folder/Id/file + PNGs; `meter/`: the 'Bar Meter Vivid 1' template, 298×95). Set `GT3MCP_ASSETS` to use another folder.
- Without harvested parts, everything still works except `image_lamp` with library titles and `meter`. Your own PNG/JPEG files always work.

## GOT3000 (.GTY)
GT Designer3 (GOT3000) projects open with GTD3_3000's own zipmgr.dll (picked from the .GTY extension). The format was learned from a real GT37 project (24 Dec 2026):
- `.GS2` source files (same text grammar), compiled `.A30`, and `G3*.INI` (UTF-16).
- Colors are 24-bit `#RRGGBB` written without leading zeros (`#FF00` = green).
- Fonts are `color,P|BP,24x100%24`.
- Device tokens add 0x8000 to the code (M100 = `8013.64/b`, D100 = `8083.640/i2`; word devices carry `2`; real = `F2`).
- Objects have no `AnchorNo`.

What works on GOT3000:
- Reading: everything.
- Generic edits: new/clone/delete screen, set, move, remove, replace_device, replace_text, raw.
- Drawing: text, rect, line, circle, polygon, polyline, table, clock, ascii, number, number_input, image (PNG), bar, meter (GTD3 library dial `Meter01_BK`, scale redrawn from the limits), comment, status_text, alarm_line.
- lamp = Lamp with the vector library frame GTD3 uses (FA Material Lamp L_01, recolored, label inside); `shape="figure"` gives a figure lamp (Ellipse/Rectangle + LampAttribute, no label).
- Switches and image_lamp use GOT3000 library frames (vector `GOTVectorImage` recolored via ParamColor, or PNG). `gt3_harvest` collects them from `.GTY` projects into `assets/lib3`.

Project-level on GOT3000 (format from the same GT37 project): user_alarm (own `SRC-ALARM.GS2`) + alarm_table, comments_set, logging_add/remove (own `SRC-LOGGING.GS2`), recipe_add, plc (IP / station only), got_ip (port 1), security (level device only), script_add/remove (GT Designer3 script language, stored inline in `SRC-COMMON.GS2` C-escaped). `gt3_settings` reads logging, recipes, user alarms, scripts, security and IPs.

Not yet on GOT3000: operator accounts/passwords (GOT3000 uses operator authentication; accounts are in the binary `OTHRPASSINF.G3G`), PLC type change, and drawing types not listed above. These are refused.

GTD3_3000 has no COM server, so `validate` only re-parses the result. Open it in GT Designer3 (GOT3000) to confirm.

## Project settings
Formats were taken from GTD3 1.340 by diffing a project before and after each setting. Every op passes GTD3's COM open + save-as, and the values survive the re-save.
- `plc`: CH1 Ethernet only, model iQ-R (PLCId 82) or iQ-F (84), unit RCPU (Type 22, 5006/UDP) or FX5CPU (24, 5562/TCP). GTD3 forces the port, so it follows the unit. Device codes are not converted. Writes G2ETHCOM.INI + GUI-IQPARAM.TXT.
- `got_ip`: G2GOTID.INI `[Ethernet_BuiltIn_Comm]` + GUI-IQPARAM.
- `security`: level mode, `class Parameter` in SRC-COMMON. Passwords are stored with a simple position cipher (see `settings.pw_encode`); `gt3_settings(reveal_passwords=True)` decodes them.
- `logging_add`: `class Logging` (after ClockSetting); BufferingSizeCommon grows by the buffer size.
- `recipe_add`: advanced recipe, SRC-ADRECIPE.GS1 + SRC-ADR-n.GS1, `RecipePath` in SRC-PROJECT, Trans.ini ADVRECIPE flags. Record values are entered on the GOT or in GTD3.
- `script_add`: `class ScriptSetting` + ScriptText TextFile + `ScriptN.txt` (ASCII).
- Triggers: `cycle:500ms`, `rise:M10`, `always` (only forms seen in real projects).
- GOT type is read-only: GTD3 converts the whole project (screens, common settings, G2COMSET), so change it in GTD3.

## Known gaps
- Device types not modelled: ER (file register block), U\G (any module), BL\S, IOST, CMD, #.
- GOT type change, other PLC makers/models, falling-edge triggers, recipe record values: GTD3 GUI.
- JPEG is always drawn at native size (GTD3 does not scale JPEG); PNG scales.
- Alarm table: only one alarm level/group; detailed per-point settings are left at their defaults.
- replace_device does not change plain Text labels such as "D100"; use replace_text for those.
- New screens have no Profile cache. GTD3 fills it in on save.
