# Diagnostic tools

Not needed for normal use; they support bug reports and development.

* `dump_clipboard.py` / `dump_clipboard.ps1` — save every Windows clipboard format to
  files. Run right after `Ctrl+C` in ChemDraw; a `clipboard_dump_<timestamp>.zip`
  appears next to the script. This is the basis of the format reverse engineering —
  attach it to issues about paste problems. The Python variant runs with any
  Python 3, including Inkscape's bundled one
  (`"C:\Program Files\Inkscape\bin\python.exe" dump_clipboard.py`).
* `probe_chemdraw_automation.ps1` — checks which ChemDraw automation routes exist on a
  machine (COM application object, OLE-server rendering). Run once with a `.cdx` file
  next to it if the save route of the edit session fails, and attach
  `probe_report.txt` to your issue:
  `powershell -ExecutionPolicy Bypass -File probe_chemdraw_automation.ps1`
