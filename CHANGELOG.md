# Changelog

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
