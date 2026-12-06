#!/usr/bin/env python3
# coding=utf-8
#
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
"""Paste from ChemDraw - Inkscape extension.

Inserts the ChemDraw drawing currently on the Windows clipboard into the
open Inkscape document as vector graphics, and stores ChemDraw's native
CDX data on the inserted group so the drawing can be reopened in ChemDraw
later (Extensions > ChemDraw > Edit Selection in ChemDraw).

If the current selection contains a group previously pasted by this
extension, that group is replaced in place (position/scale preserved).
"""

import sys

import inkex

from chemdraw_common import (
    convert_emf_to_svg,
    find_chemdraw_group_in_selection,
    import_scale_or_warn,
    import_svg_as_group,
    place_at_view_center,
    randomize_ids,
    read_chemdraw_clipboard,
    replace_group,
    resolve_cdx,
)


class PasteFromChemDraw(inkex.EffectExtension):

    def add_arguments(self, pars):
        # Test hooks (not exposed in the .inx): feed files instead of the
        # Windows clipboard so the pipeline can be exercised headlessly.
        pars.add_argument("--emf-file", type=str, dest="emf_file", default=None)
        pars.add_argument("--cdx-file", type=str, dest="cdx_file", default=None)

    def effect(self):
        emf, cdx = self.acquire_content()
        scale = import_scale_or_warn(emf)
        svg_path = convert_emf_to_svg(emf, cdx)
        group = import_svg_as_group(self, svg_path, cdx, scale)

        old = find_chemdraw_group_in_selection(self)
        if old is not None:
            replace_group(old, group)
        else:
            place_at_view_center(self, group, emf, scale)
            self.svg.get_current_layer().append(group)
            randomize_ids(group)

    def acquire_content(self):
        """Return (emf_bytes, cdx_bytes); raises AbortExtension if unusable."""
        if self.options.emf_file:  # test mode
            with open(self.options.emf_file, "rb") as f:
                emf = f.read()
            cdx = None
            if self.options.cdx_file:
                with open(self.options.cdx_file, "rb") as f:
                    cdx = f.read()
            ole = None
        else:
            if not sys.platform.startswith("win"):
                raise inkex.AbortExtension(
                    "'Paste from ChemDraw' reads the Windows clipboard and "
                    "therefore only works in Inkscape for Windows.")
            emf, cdx, ole = read_chemdraw_clipboard()

        if emf is None:
            raise inkex.AbortExtension(
                "No ChemDraw picture found on the clipboard.\n"
                "Select something in ChemDraw (or a ChemDraw object in "
                "Word/PowerPoint) and press Ctrl+C, then run this again.")
        return emf, resolve_cdx(emf, cdx, ole)


if __name__ == "__main__":
    PasteFromChemDraw().run()
