# inkscape-chemdraw

<div align="center">
<em><b>Paste ChemDraw structures into Inkscape as editable vector graphics —
round-trip editing included.</b></em>
</div>

<div align="center">

[![License: GPL v2+](https://img.shields.io/badge/License-GPL_v2%2B-blue.svg)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey.svg)](#tested-versions)
[![Inkscape: 1.2+](https://img.shields.io/badge/Inkscape-1.2%2B-4a8a2c.svg)](https://inkscape.org)
[![ChemDraw: 25 tested](https://img.shields.io/badge/ChemDraw-25_tested-1f6feb.svg)](#tested-versions)

</div>

<p align="center">
  <a href="#description">Description</a> •
  <a href="#features">Features</a> •
  <a href="#tested-versions">Tested Versions</a> •
  <a href="#installation">Installation</a> •
  <a href="#usage">Usage</a> •
  <a href="#how-it-works">How It Works</a> •
  <a href="#contributing">Contributing</a> •
  <a href="#license">License</a>
</p>

---

![Pasting a ChemDraw drawing into Inkscape](docs/demo-pasting.gif)

(Same clip as [MP4](docs/demo-pasting.mp4); round-trip editing demo further below.)

## Description

Chemists draw structures and reactions in ChemDraw, but publication figures are often
assembled in a real vector editor. In Word and PowerPoint, ChemDraw content can be
pasted directly and reopened by double-click; Inkscape had no equivalent, forcing a
slow export/import cycle — save as SVG, import, and start over for every correction.

inkscape-chemdraw closes that gap: copy in ChemDraw, paste in Inkscape, and reopen the
pasted object in ChemDraw at any time. Modifications are applied in place — position
and scale in the figure are preserved.

## Features

* **Paste** (`Extensions > ChemDraw > Paste from ChemDraw`): inserts the copied drawing
  as real vectors (text stays text) at true print size, centered on the current view
* **Round trip** (`Extensions > ChemDraw > Edit Selection in ChemDraw`): opens the
  object in ChemDraw; saving there (`Ctrl+S`) updates the Inkscape object in place
* **Office recovery**: ChemDraw objects copied out of Word/PowerPoint paste with their
  chemistry data intact — figures stuck in old documents become editable again
* Multiple redundant sources for the native CDX data (clipboard format, OLE stream,
  metafile-embedded copy), so re-editability survives unusual copy paths
* No dependencies beyond Inkscape and ChemDraw themselves

## Tested Versions

| Component             | Version                 | Status                   |
|-----------------------|-------------------------|--------------------------|
| ChemDraw Professional | 25.0.2.14 on Windows 11 | verified incl. edit-on-save |
| ChemDraw Professional | 26.1.0.6327 on Windows 11 | paste verified (0.3.3) |
| Inkscape              | 1.4.4 (Windows)         | verified manually        |
| Inkscape              | 1.4.2 (Linux, headless) | verified, automated tests|

Reports for other combinations (ChemDraw 18–26, Inkscape 1.2+) are welcome — see
[Contributing](#contributing).

## Installation

1. Download this repository (Code > Download ZIP, or `git clone`)
2. Copy all six files from `extension/` into your user extension folder:
   `%APPDATA%\inkscape\extensions` (paste this into the Explorer address bar)
3. Restart Inkscape — the entries appear under `Extensions > ChemDraw`

Recommended: assign a keyboard shortcut (e.g. `Ctrl+Shift+V`) to *Paste from ChemDraw*
under `Edit > Preferences > Interface > Keyboard`, search for "ChemDraw".

## Usage

**Paste.** Select and copy in ChemDraw (`Ctrl+C`), then run
`Extensions > ChemDraw > Paste from ChemDraw` in Inkscape.

**Edit.** Select a pasted object and run `Extensions > ChemDraw > Edit Selection in
ChemDraw`. The drawing opens in ChemDraw while Inkscape waits (cancel in Inkscape to
abort). Commit your changes with `Ctrl+S` in ChemDraw — the Inkscape object updates in
place. Copying instead (`Ctrl+A`, `Ctrl+C`) commits as well and works on any machine.

![Round-trip editing demo](docs/demo-editing.gif)

(Same clip as [MP4](docs/demo-editing.mp4).)

**Update by re-pasting.** Running *Paste from ChemDraw* while a pasted object is
selected replaces that object instead of inserting a new one.

**From Word/PowerPoint.** Click a ChemDraw object in the document, `Ctrl+C`, then
paste in Inkscape as usual.

**Troubleshooting.** Every run leaves its working files in `%TEMP%\inkscape_chemdraw`
(one `run-<id>` subfolder per Inkscape process).
For bug reports, include the error text and a zip of that folder. The scripts in
`tools/` answer machine-specific automation questions.

## How It Works

ChemDraw's copy places the native CDX document and a vector metafile (EMF) on the
clipboard; the metafile itself carries a second CDX copy, and Office embeddings a
third. The extension converts the EMF to SVG with a headless Inkscape call and stores
the CDX base64-encoded on the pasted group in a dedicated XML namespace. Editing
writes the CDX back to a file, opens it in ChemDraw, and watches for a save (the
picture is then re-exported by ChemDraw itself through its COM automation interface)
or a copy. Details: [docs/internals.md](docs/internals.md) (file/clipboard formats) and
[docs/development.md](docs/development.md) (architecture, test harness).

## Contributing

This project is young and needs testers:

* Report whether it works with your ChemDraw/Inkscape/Windows combination — open an
  issue with the three version numbers and what happened
* If the save route of the edit session fails on your machine, run
  `tools/probe_chemdraw_automation.ps1` once and attach `probe_report.txt`
* For paste problems, attach the zip produced by `tools/dump_clipboard.py`
* Pull requests are welcome — [docs/development.md](docs/development.md) describes the
  headless test harness that must pass

## License

GPL-2.0-or-later — see [LICENSE](LICENSE).

## AI Assistance

This extension was developed with Anthropic's Claude (Fable) as a coding agent,
directed and reviewed by the author. Behavior is validated by the test
suite described in [docs/development.md](docs/development.md).
