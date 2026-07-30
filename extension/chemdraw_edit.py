#!/usr/bin/env python3
# coding=utf-8
#
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
"""Edit Selection in ChemDraw - Inkscape extension (live session).

Takes the selected group that was pasted by "Paste from ChemDraw", writes
its native CDX data to a temp .cdx file, opens it in ChemDraw and WAITS.
The session commits - i.e. the Inkscape object is updated in place - as
soon as one of these happens in ChemDraw:

  * you SAVE the document (Ctrl+S). The updated file is read back and its
    picture is produced by ChemDraw's own OLE renderer (chemdraw_render.ps1,
    the same machinery Word uses to draw embedded objects); or
  * you COPY the drawing (Ctrl+A, Ctrl+C). The clipboard content is used
    directly (this path needs no OLE automation and always works).

While the session is open, Inkscape is busy (like Word while an embedded
object is being edited); use Inkscape's cancel button to abort without
changes. The session times out after 30 minutes.
"""

import base64
import os
import re
import subprocess
import sys
import tempfile
import time

import inkex

from chemdraw_common import (
    DEBUG_DIR,
    __version__,
    cdx_bounding_box,
    cdx_slice,
    clipboard_sequence_number,
    convert_emf_to_svg,
    find_chemdraw_group_in_selection,
    import_svg_as_group,
    ns_attr,
    parse_emf_frame,
    read_chemdraw_clipboard,
    replace_group,
    resolve_cdx,
)

SESSION_TIMEOUT_S = 30 * 60
POLL_INTERVAL_S = 0.5


def find_powershell():
    cand = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                        "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    if os.path.isfile(cand):
        return cand
    import shutil
    return shutil.which("powershell")


def render_cdx_to_emf(cdx_path, cdx_bytes):
    """Render a .cdx file to EMF bytes via ChemDraw's OLE server, or None.

    Uses chemdraw_render.ps1 (next to this script): OleCreateFromFile +
    OleDraw into an EMF device context. The drawing extent comes from the
    CDX BoundingBox property (1/65536 pt units).
    """
    bbox = cdx_bounding_box(cdx_bytes)
    if bbox is None:
        return None
    width_pt = max(bbox[2] - bbox[0], 1.0)
    height_pt = max(bbox[3] - bbox[1], 1.0)
    width_hm = int(round(width_pt * 2540.0 / 72.0))   # pt -> 0.01 mm
    height_hm = int(round(height_pt * 2540.0 / 72.0))

    ps = find_powershell()
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "chemdraw_render.ps1")
    if not (ps and os.path.isfile(script)):
        return None

    emf_path = os.path.join(DEBUG_DIR, "rendered.emf")
    if os.path.exists(emf_path):
        os.remove(emf_path)
    cmd = [ps, "-NoProfile", "-Sta", "-ExecutionPolicy", "Bypass",
           "-File", script, "-CdxPath", cdx_path, "-EmfPath", emf_path,
           "-WidthHM", str(width_hm), "-HeightHM", str(height_hm)]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (subprocess.TimeoutExpired, OSError):
        return None
    if not os.path.isfile(emf_path) or os.path.getsize(emf_path) == 0:
        with open(os.path.join(DEBUG_DIR, "render_error.txt"), "wb") as f:
            f.write(proc.stdout + b"\n" + proc.stderr)
        return None
    with open(emf_path, "rb") as f:
        emf = f.read()
    return emf if parse_emf_frame(emf) else None


class EditInChemDraw(inkex.EffectExtension):

    def add_arguments(self, pars):
        # Test hooks (not exposed in the .inx).
        pars.add_argument("--dump-cdx-to", type=str, dest="dump_cdx_to", default=None)
        pars.add_argument("--simulate-emf-file", type=str, dest="sim_emf", default=None)
        pars.add_argument("--simulate-cdx-file", type=str, dest="sim_cdx", default=None)

    def effect(self):
        node = find_chemdraw_group_in_selection(self)
        if node is None:
            raise inkex.AbortExtension(
                "Please select an object that was inserted with "
                "Extensions > ChemDraw > Paste from ChemDraw.")

        cdx_b64 = node.get(ns_attr("cdx"))
        if not cdx_b64:
            raise inkex.AbortExtension(
                "This ChemDraw object carries no editable ChemDraw data (the "
                "clipboard contained no CDX when it was pasted).")
        try:
            cdx = base64.b64decode(cdx_b64)
        except Exception as exc:
            raise inkex.AbortExtension(
                "Stored ChemDraw data could not be decoded: %s" % exc)

        if self.options.dump_cdx_to:  # test mode: just export the CDX
            with open(self.options.dump_cdx_to, "wb") as f:
                f.write(cdx)
            return

        if self.options.sim_emf:  # test mode: commit without ChemDraw
            with open(self.options.sim_emf, "rb") as f:
                emf = f.read()
            new_cdx = None
            if self.options.sim_cdx:
                with open(self.options.sim_cdx, "rb") as f:
                    new_cdx = f.read()
            self.commit(node, emf, resolve_cdx(emf, new_cdx, None))
            return

        if not sys.platform.startswith("win"):
            raise inkex.AbortExtension(
                "'Edit Selection in ChemDraw' only works on Windows.")

        os.makedirs(DEBUG_DIR, exist_ok=True)
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", node.get("id") or "object")
        path = os.path.join(DEBUG_DIR, "edit_%s.cdx" % safe_id)
        with open(path, "wb") as f:
            f.write(cdx)

        mtime0 = os.path.getmtime(path)
        seq0 = clipboard_sequence_number()

        try:
            os.startfile(path)  # opens ChemDraw via the .cdx file association
        except OSError as exc:
            raise inkex.AbortExtension(
                "Could not launch ChemDraw for %s: %s" % (path, exc))

        render_failed = False
        deadline = time.time() + SESSION_TIMEOUT_S
        while time.time() < deadline:
            time.sleep(POLL_INTERVAL_S)

            # Commit gesture 1: the user copied in ChemDraw (Ctrl+A, Ctrl+C).
            seq = clipboard_sequence_number()
            if seq != seq0:
                seq0 = seq
                try:
                    emf, ccdx, ole = read_chemdraw_clipboard()
                except inkex.AbortExtension:
                    continue  # clipboard temporarily locked; retry next poll
                if emf is not None:
                    new_cdx = resolve_cdx(emf, ccdx, ole)
                    if new_cdx is not None:
                        self.commit(node, emf, new_cdx)
                        return

            # Commit gesture 2: the user saved in ChemDraw (Ctrl+S).
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if mtime != mtime0:
                mtime0 = mtime
                time.sleep(0.4)  # let ChemDraw finish writing
                with open(path, "rb") as f:
                    new_cdx = cdx_slice(f.read())
                if new_cdx is None:
                    continue
                emf = render_cdx_to_emf(path, new_cdx)
                if emf is not None:
                    self.commit(node, emf, new_cdx)
                    return
                render_failed = True  # keep waiting; Ctrl+C still works

        msg = ("The ChemDraw edit session timed out - the object was NOT "
               "changed.\nCommit an edit by saving (Ctrl+S) or copying "
               "(Ctrl+A, Ctrl+C) in ChemDraw while the session is open.")
        if render_failed:
            msg += ("\n\nNote: a save WAS detected, but rendering via "
                    "ChemDraw's OLE server failed on this machine - please "
                    "use Ctrl+A, Ctrl+C instead and report this (see "
                    "%s\\render_error.txt)." % DEBUG_DIR)
        raise inkex.AbortExtension(msg)

    def commit(self, node, emf, new_cdx):
        svg_path = convert_emf_to_svg(emf, new_cdx)
        group = import_svg_as_group(self, svg_path, new_cdx)
        replace_group(node, group)


if __name__ == "__main__":
    EditInChemDraw().run()
