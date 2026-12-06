# Changelog

## 0.3.3 — 2026-12-06

* Pasted drawings now have their true size. Before, they came in at the ratio of
  the screen's display-scaling resolution to its physical resolution, for example
  76 % on a high-resolution laptop screen at 150 % scaling. The correction is read
  from the metafile for every paste and stored as `chemdraw:import-scale`
* Pasted drawings now land at the center of the view. Before, they were offset by
  the selection's position on the ChemDraw page, sometimes off the page
* Editing keeps the drawing's size on the page, also when ChemDraw runs on a screen
  with other display scaling than at paste time
* Drawings pasted with 0.3.2 or earlier keep their size when edited. To bring one
  to true size, delete it and paste it again

## 0.3.2 — 2026-07-30

Hardening after an independent code review:

* Edit session: a temporarily locked clipboard no longer swallows a copy commit
* Renderer: refuses to export a different document than the one being edited;
  cleans up only ChemDraw instances whose process it spawned itself; meaningful
  exit codes and failure reasons (`render_error.txt` on every failure path)
* Clipboard access: fixed a `GlobalLock` leak on empty payloads
* Corrupt or truncated CDX/EMF input degrades gracefully instead of raising
* An unparseable direct CDX no longer suppresses the fallback sources
* Per-process debug folders (`%TEMP%\inkscape_chemdraw\run-<id>`) so concurrent
  Inkscape windows cannot clobber each other's working files
* `.inx` dependency declarations make incomplete installs fail loudly at load

## 0.3.1 — 2026-07-30

* Save-route renderer switched to ChemDraw's COM automation
  (`ChemDraw_x64.Application`: `Documents.Open` + `SaveAs`), verified on
  ChemDraw 25. The previously attempted OLE render (`OleCreateFromFile` +
  `OleDraw`) is rejected by ChemDraw's server.
* The renderer never closes or quits a ChemDraw instance that was already running.

## 0.3.0 — 2026-07-30

First public release.

* Paste from ChemDraw: clipboard EMF converted to SVG via headless Inkscape; native
  CDX stored on the pasted group; placement at the view center at true print size;
  in-place replacement when a previously pasted object is selected
* Edit Selection in ChemDraw: live session — commits on save in ChemDraw (picture
  rendered through the OLE server) or on copy; position, scale and id preserved
* CDX recovery fallback chain: clipboard format → OLE stream (Office copies) →
  EMF-embedded CDIF chunks → Office nested metafile
* Diagnostic tools: full clipboard dump, ChemDraw automation probe

Versions 0.1 and 0.2 were internal development iterations.
