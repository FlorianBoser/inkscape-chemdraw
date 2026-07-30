# Development

## Layout

```
extension/   the installable extension (copy contents to %APPDATA%\inkscape\extensions)
  chemdraw_common.py    shared: CDX/EMF parsing, clipboard, conversion, placement
  chemdraw_paste.py/.inx    Extensions > ChemDraw > Paste from ChemDraw
  chemdraw_edit.py/.inx     Extensions > ChemDraw > Edit Selection in ChemDraw
  chemdraw_render.ps1   renders a .cdx to EMF via ChemDraw's OLE server (save route)
docs/        format internals and this file
tools/       diagnostics (clipboard dump, automation probe)
tests/       headless test documents and instructions
```

## Architecture in one paragraph

Paste: read `CF_ENHMETAFILE` + native CDX from the Windows clipboard (ctypes, no
external packages) → convert the EMF to SVG by invoking Inkscape itself headlessly →
wrap the result in a `<g>` tagged with the base64 CDX → insert at the view center, or
replace the selected previously-pasted group (transform preserved). Edit: write the
stored CDX to `%TEMP%\inkscape_chemdraw\edit_<id>.cdx`, open it via the `.cdx` file
association, then poll both the file mtime (user saved → export via
`chemdraw_render.ps1`, which drives ChemDraw's COM automation server:
`Documents.Open` + `SaveAs("*.emf")`; verified on ProgID `ChemDraw_x64.Application`)
and the clipboard sequence number (user copied → use the clipboard directly); on
either commit, replace the group in place. The COM helper never closes or quits a
ChemDraw that was already running. (The OLE-render route, `OleCreateFromFile` +
`OleDraw`, is rejected by ChemDraw's server — do not resurrect it.) Extensions apply document changes only on return,
which is why the edit session blocks Inkscape while ChemDraw is open.

## Headless test harness

The extensions have CLI hooks (not exposed in the `.inx` GUI) so the full pipeline
runs on any OS without ChemDraw or a clipboard:

| Hook | Extension | Effect |
|---|---|---|
| `--emf-file`, `--cdx-file` | paste | use files instead of the clipboard |
| `--id=<group id>` | both | acts as the user's selection |
| `--dump-cdx-to=<path>` | edit | write the stored CDX and exit |
| `--simulate-emf-file`, `--simulate-cdx-file` | edit | commit an update without a live session |

Example (Linux, using an extracted Inkscape AppImage):

```sh
export PYTHONPATH=<appimage>/usr/share/inkscape/extensions
export INKSCAPE_COMMAND=<appimage>/AppRun
python3 extension/chemdraw_paste.py \
  --emf-file=sample.emf --cdx-file=sample.cdx \
  --output=out.svg tests/testdocs/blank_px.svg
```

Expected results are described in `tests/README.md`. Real ChemDraw clipboard samples
are not part of the repository; capture your own with `tools/dump_clipboard.py`
(run it right after `Ctrl+C` in ChemDraw).

## Release packaging

A release zip is simply the seven files of `extension/` (including `README.md` if
desired) in one folder. Version lives in `chemdraw_common.py` (`__version__`) and is
stamped on every pasted group (`chemdraw:version`).
