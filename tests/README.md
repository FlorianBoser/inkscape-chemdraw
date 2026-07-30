# Tests

The pipeline is tested headlessly via the CLI hooks described in
[docs/development.md](../docs/development.md). `testdocs/` contains two minimal target
documents: `blank_px.svg` (default Inkscape units) and `blank_mm.svg` (mm user units).

With a captured sample (`sample.emf` + `sample.cdx`, see `tools/dump_clipboard.py`),
the following must hold:

1. **Paste (px document)** — `chemdraw_paste.py --emf-file=… --cdx-file=…
   --output=out.svg tests/testdocs/blank_px.svg` produces exactly one `<g>` with a
   `chemdraw:cdx` attribute inside the layer; the base64 payload is byte-identical to
   the input CDX; the transform is a pure `translate(…)`.
2. **Paste (mm document)** — same against `blank_mm.svg`; the transform is
   `matrix(0.264583 0 0 0.264583 …)` (the 25.4/96 unit conversion).
3. **Replace** — re-running paste with `--id=<group id>` on the output of (1) leaves
   exactly one tagged group, keeping the original id and transform.
4. **Round trip** — `chemdraw_edit.py --id=<group id> --dump-cdx-to=rt.cdx` writes a
   file byte-identical to the input CDX.
5. **Simulated edit commit** — `chemdraw_edit.py --id=<group id>
   --simulate-emf-file=… --simulate-cdx-file=…` replaces the group in place (id and
   transform kept, `chemdraw:cdx` updated).
6. **Office recovery** — paste with only `--emf-file=<word-copied.emf>` (no CDX) still
   stores a valid CDX, recovered from the metafile.

Real ChemDraw clipboard samples are not included in this repository (they contain
research content). Capture your own with `tools/dump_clipboard.py`.
