# Tests

The pipeline is tested headlessly via the CLI hooks described in
[docs/development.md](../docs/development.md). `testdocs/` contains two minimal target
documents: `blank_px.svg` (default Inkscape units) and `blank_mm.svg` (mm user units).

With a captured sample (`sample.emf` + `sample.cdx`, see `tools/dump_clipboard.py`),
the following must hold:

1. **Paste (px document)** — `chemdraw_paste.py --emf-file=… --cdx-file=…
   --output=out.svg tests/testdocs/blank_px.svg` produces exactly one `<g>` with a
   `chemdraw:cdx` attribute inside the layer; the base64 payload is byte-identical to
   the input CDX; the transform is `matrix(k 0 0 k …)` with `k` the import scale of
   the EMF, stored as `chemdraw:import-scale` (1.31032 for samples copied on a
   188.7-dpi screen at 150 % scaling, see `docs/internals.md`, Geometry).
2. **Paste (mm document)** — same against `blank_mm.svg`; the transform is
   `matrix(0.264583·k 0 0 0.264583·k …)` (the 25.4/96 unit conversion times the
   import scale, 0.346688 for the samples above).
3. **Replace** — re-running paste with `--id=<group id>` on the output of (1) leaves
   exactly one tagged group, keeping the original id and transform.
4. **Round trip** — `chemdraw_edit.py --id=<group id> --dump-cdx-to=rt.cdx` writes a
   file byte-identical to the input CDX.
5. **Simulated edit commit** — `chemdraw_edit.py --id=<group id>
   --simulate-emf-file=… --simulate-cdx-file=…` replaces the group in place (id and
   transform kept, `chemdraw:cdx` updated).
6. **Office recovery** — paste with only `--emf-file=<word-copied.emf>` (no CDX) still
   stores a valid CDX, recovered from the metafile.
7. **True size** — in the output of (2), the most common bond measures the document's
   `BondLength` (± 0.03 mm), label font sizes equal its `LabelSize` (± 0.1 pt), and
   the group's bounding box (`inkscape --query-all`) is as wide as the CDX
   BoundingBox (± 3 %). The px and mm documents give the same physical size.
8. **Centering** — the group's bounding-box center lies within 1 mm of the view
   center (`inkscape:cx`, `inkscape:cy` of the test document).
9. **Size kept on edit** — (5) with the same EMF leaves size and position unchanged.
   With an EMF whose header claims a different screen (for example `szlDevice`
   patched to 1955 × 1220 px, which makes the physical resolution equal the 144-dpi
   logical one), the bond length in the document stays the same.

Real ChemDraw clipboard samples are not included in this repository (they contain
research content). Capture your own with `tools/dump_clipboard.py`.
