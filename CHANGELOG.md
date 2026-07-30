# Changelog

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
