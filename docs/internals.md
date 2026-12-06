# Format internals

What ChemDraw actually puts on the clipboard and in files, as verified against
ChemDraw Professional 25.0.2.14 (Windows 11). Function names refer to
`extension/chemdraw_common.py`.

## Clipboard contents of a ChemDraw copy

`Ctrl+C` in ChemDraw registers about 14 formats. The relevant ones:

| Clipboard format | Content |
|---|---|
| `ChemDraw Interchange Format` (registered name; numeric id varies per session — always resolve by name) | the raw binary CDX document, byte-identical to a saved `.cdx` file |
| `CF_ENHMETAFILE` (14) | vector picture; dual GDI/EMF+ metafile, see below |
| `Embed Source` / `Native` | OLE compound file; its `CONTENTS` stream is the same CDX again |
| `OwnerLink` | OLE ProgID, e.g. `ChemDraw_x64.Document.6.0` |
| others | SMILES, SLN, MDL sketch/ct, `ChemDraw Structure Data` |

When a ChemDraw *object inside Word/PowerPoint* is copied, the ChemDraw-native
clipboard format is absent, but `Embedded Object`/`Native` (OLE compound file with the
CDX) and a re-wrapped EMF are present.

## The EMF

ChemDraw emits a *dual* metafile: a complete classic-GDI drawing (polylines, beziers,
paths, `EXTTEXTOUTW` text records — this is what Inkscape's built-in EMF importer
renders) plus a parallel EMF+ stream. Two properties matter:

* All pens are `PS_SOLID`; dashed and hashed bonds are drawn as individual segments.
  Inkscape's known dashed-pen EMF import bug therefore does not affect ChemDraw
  content.
* The EMF+ stream embeds a full copy of the CDX: `EmfPlusComment` records (type
  0x4003) inside `EMR_COMMENT`/`EMF+` records, each chunk prefixed `CDIF\0`
  (`extract_cdif_cdx`). Older ChemDraw versions used plain GDI comment records with
  the same `CDIF\0` prefix; both are handled. The concatenated chunks are
  byte-identical to the clipboard CDX (plus alignment padding).

When Office re-copies a pasted picture, it wraps the *original* ChemDraw metafile as a
nested `EmfPlusObject` image (type 0x4008, split over continuation records; a record
with flag 0x8000 starts with a 4-byte `TotalObjectSize`). Reassembling those chunks
yields the nested EMF, whose comments again contain the CDX
(`extract_nested_metafile_cdx`). The recovered CDX may carry an extra document Name
property — ChemDraw re-serializes when embedding.

## Binary CDX essentials

* Magic `VjCD0100`, followed by 14 reserved bytes (22-byte header total)
* Then a tagged stream: tags are little-endian `uint16`. Tag ≥ 0x8000 opens an object
  (followed by a 4-byte object id); tag 0x0000 closes the current object; any other
  tag is a property with a `uint16` length (0xFFFF escapes to a `uint32` length),
  then the value
* A document can therefore be sliced out of any surrounding bytes by walking the
  stream until the top-level object closes (`cdx_slice`)
* Property 0x0204 (BoundingBox) on the Document object: four `int32` values in the
  order top, left, bottom, right, in units of 1/65536 pt (`cdx_bounding_box`)

Specification mirrors: [IUPAC copy of the CDX SDK](https://github.com/IUPAC/IUPAC-FAIRSpec/tree/master/specs/cdx_cdxml),
[browsable mirror](https://chemapps.stolaf.edu/iupac/cdx/sdk/). The clipboard chapter
is only in the [Wayback snapshot](https://web.archive.org/web/20191122231834/http://www.cambridgesoft.com/services/documentation/sdk/chemdraw/cdx/Clipboard.htm).

## SVG tagging schema

A pasted drawing is one `<g>` in the target document with attributes in the namespace
`https://github.com/inkscape-chemdraw/inkscape-chemdraw` (a stable identifier — do not
change it, existing documents carry it):

| Attribute | Content |
|---|---|
| `chemdraw:cdx` | base64 of the native CDX document |
| `chemdraw:version` | extension version that created the group |
| `chemdraw:import-scale` | factor from the group's content coordinates to true size (see Geometry), since 0.3.3 |

`Edit Selection in ChemDraw` finds the group by walking up from the selection to the
first element with `chemdraw:version`.

## Geometry

Inkscape's EMF importer outputs 96-dpi CSS px (no `viewBox`) and shifts the content
so that it starts at the origin. It converts the EMF's device pixels at the
*physical* resolution of the reference screen stored in the EMF header,
`25.4 * (szlDevice.cx + szlDevice.cy) / (szlMillimeters.cx + szlMillimeters.cy)` dpi
(`src/extension/internal/emf-inout.cpp`). ChemDraw, however, draws in *logical*
pixels at the Windows display-scaling resolution, which the EMF+ header records as
`LogicalDpiX` (96 at 100 %, 144 at 150 %). The imported drawing is therefore
`logical / physical` of its true size. The correction is the import scale
`physical dpi / LogicalDpiX` (`emf_import_scale`).

Measured on a 2560 × 1600 px, 345 × 215 mm laptop screen at 150 % scaling
(ChemDraw 25 and 26): 188.69 / 144 = 1.3103, the same factor Word applies to the
ChemDraw object. The factor depends on the screen configuration of the machine
that copied the drawing, so it is computed for every paste and never hard-coded.
Versions up to 0.3.2 ignored it and pasted at 76 % of the true size on that screen.

On insertion the group gets `translate(view_center - scale * content_center)`
combined with `scale(scale)`, where `scale = import_scale * unittouu("1px")` maps
importer px to true size in the target document's user units (`unittouu("1px")` is 1
for default Inkscape documents, 25.4/96 for mm-based ones). `content_center` is half
the EMF frame size, as the importer places the content at the origin. A metafile
without EMF+ header is inserted uncorrected, with a warning.

On in-place replacement the previous group's transform is kept and multiplied by
`new import scale / old import scale`, so the drawing keeps its size on the page even
when the edit happens on a screen with other display scaling. Groups pasted by 0.3.2
or earlier carry no import scale and keep their current (uncorrected) size.
