#!/usr/bin/env python3
# coding=utf-8
#
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
"""Shared code for the inkscape-chemdraw extensions.

Format knowledge (verified against ChemDraw 25.0.2.14, July 2026):
  * clipboard format "ChemDraw Interchange Format" = raw binary CDX
    (magic "VjCD0100", 22-byte header, then a tagged object/property stream)
  * CF_ENHMETAFILE = dual GDI/EMF+ metafile; the classic GDI part is a
    complete vector drawing which Inkscape's internal EMF importer renders;
    the EMF+ stream additionally embeds the same CDX in EmfPlusComment
    (0x4003) records as "CDIF\\0"-prefixed chunks
  * OLE "Embedded Object"/"Native"/"Embed Source" = OLE compound file with
    the CDX in its CONTENTS stream (present when a ChemDraw object is
    copied out of Word/PowerPoint)
  * CDX property 0x0204 (BoundingBox) on the Document object: 4 x int32
    (top, left, bottom, right) in units of 1/65536 pt
"""

import base64
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

import inkex

__version__ = "0.3.2"

# Stable identifier baked into every pasted document - never change it, or
# existing figures lose round-trip recognition. Opaque URI, not a web address.
CHEMDRAW_NS = "https://github.com/inkscape-chemdraw/inkscape-chemdraw"
CDX_CLIPBOARD_NAME = "ChemDraw Interchange Format"
OLE_CLIPBOARD_NAMES = ("Embedded Object", "Native", "Embed Source")
CF_ENHMETAFILE = 14
CDX_MAGIC = b"VjCD0100"
CDX_HEADER_LEN = 22  # 8-byte magic + 14 reserved bytes
CDX_PROP_BOUNDING_BOX = 0x0204
EMF_UNITS_TO_PX = 96.0 / 2540.0  # EMF frame unit is 0.01 mm; SVG px are 96 dpi

# Per-process subdirectory: concurrent Inkscape windows must not clobber
# each other's working files. Bug reports should zip the whole parent folder.
DEBUG_DIR = os.path.join(tempfile.gettempdir(), "inkscape_chemdraw",
                         "run-%d" % os.getpid())


def ns_attr(name):
    return "{%s}%s" % (CHEMDRAW_NS, name)


# ---------------------------------------------------------------------------
# CDX parsing
# ---------------------------------------------------------------------------

def cdx_slice(data):
    """Find a binary CDX document inside `data` and return exactly its bytes.

    Walks the CDX tag structure (objects open with a tag >= 0x8000 followed
    by a 4-byte id, properties carry a 16/32-bit length, 0x0000 closes an
    object) until the top-level Document object closes.
    """
    start = data.find(CDX_MAGIC)
    if start < 0:
        return None
    pos = start + CDX_HEADER_LEN
    depth = 0
    n = len(data)
    while pos + 2 <= n:
        tag = int.from_bytes(data[pos:pos + 2], "little")
        pos += 2
        if tag == 0:
            if depth == 0:
                return data[start:pos]
            depth -= 1
        elif tag & 0x8000:
            pos += 4
            depth += 1
        else:
            if pos + 2 > n:
                return None
            length = int.from_bytes(data[pos:pos + 2], "little")
            pos += 2
            if length == 0xFFFF:
                length = int.from_bytes(data[pos:pos + 4], "little")
                pos += 4
            pos += length
    return None


def cdx_bounding_box(cdx):
    """Return the document (left, top, right, bottom) in points, or None."""
    try:
        if cdx[:8] != CDX_MAGIC:
            return None
        pos = CDX_HEADER_LEN
        (tag,) = struct.unpack_from("<H", cdx, pos)
        if tag != 0x8000:  # document object
            return None
        pos += 2 + 4
        while pos + 2 <= len(cdx):
            (tag,) = struct.unpack_from("<H", cdx, pos)
            pos += 2
            if tag == 0 or tag & 0x8000:
                return None  # document has no bounding box property
            (length,) = struct.unpack_from("<H", cdx, pos)
            pos += 2
            if length == 0xFFFF:
                (length,) = struct.unpack_from("<I", cdx, pos)
                pos += 4
            if tag == CDX_PROP_BOUNDING_BOX and length >= 16:
                top, left, bottom, right = struct.unpack_from("<4i", cdx, pos)
                return (left / 65536.0, top / 65536.0,
                        right / 65536.0, bottom / 65536.0)
            pos += length
    except struct.error:
        pass
    return None


# ---------------------------------------------------------------------------
# EMF parsing
# ---------------------------------------------------------------------------

def parse_emf_frame(emf):
    """Return the EMF frame rectangle (x0, y0, x1, y1) in 0.01 mm, or None."""
    if len(emf) < 88:
        return None
    (itype,) = struct.unpack_from("<I", emf, 0)
    if itype != 1 or emf[40:44] != b" EMF":
        return None
    return struct.unpack_from("<4i", emf, 24)


def _iter_emfplus_records(emf):
    """Yield (type, flags, data) for each EMF+ record inside EMF comments.

    Legacy plain GDI "CDIF" comments are yielded with type None.
    """
    if len(emf) < 8:
        return
    try:
        (hdr_size,) = struct.unpack_from("<I", emf, 4)
        off = hdr_size
        while off + 8 <= len(emf):
            (rtype, rsize) = struct.unpack_from("<II", emf, off)
            if rsize < 8 or off + rsize > len(emf):
                return
            if rtype == 70:  # EMR_COMMENT
                (datasize,) = struct.unpack_from("<I", emf, off + 8)
                payload = emf[off + 12: off + 12 + datasize]
                if payload[:5] == b"CDIF\x00":
                    yield None, 0, payload
                elif payload[:4] == b"EMF+":
                    p = 4
                    while p + 12 <= len(payload):
                        (ptype, pflags, psize) = struct.unpack_from("<HHI", payload, p)
                        (pdsz,) = struct.unpack_from("<I", payload, p + 8)
                        yield (ptype, pflags,
                               payload[p + 12: p + 12 + min(pdsz, len(payload) - p - 12)])
                        if psize < 12:
                            break
                        p += psize
            off += rsize
    except struct.error:
        return


def extract_cdif_cdx(emf):
    """Extract the CDX embedded in an EMF's comment records, or None.

    ChemDraw 25 stores it in EmfPlusComment (0x4003) records inside EMF+
    comments; older versions used plain GDI comments. Both are handled.
    """
    if parse_emf_frame(emf) is None:
        return None
    chunks = []
    for ptype, _flags, data in _iter_emfplus_records(emf):
        if ptype in (None, 0x4003) and data[:5] == b"CDIF\x00":
            chunks.append(data[5:])
    if not chunks:
        return None
    return cdx_slice(b"".join(chunks))


def extract_nested_metafile_cdx(emf):
    """Last-resort CDX recovery for Office-re-wrapped EMFs.

    When a ChemDraw object's picture passes through Word/PowerPoint, Office
    replays the original metafile into an EmfPlusObject image (0x4008),
    split over continuation records (flag 0x8000 = 4-byte TotalObjectSize
    prefix). Reassemble the nested EMF and extract its CDX. The recovered
    CDX may carry an extra document Name property compared to the original
    (ChemDraw re-serializes on embedding) - still a valid document.
    """
    if parse_emf_frame(emf) is None:
        return None
    parts = []
    for ptype, pflags, data in _iter_emfplus_records(emf):
        if ptype == 0x4008:
            if pflags & 0x8000:
                data = data[4:]
            parts.append(data)
    blob = b"".join(parts)
    idx = blob.find(b" EMF")
    if idx < 40:
        return None
    nested = blob[idx - 40:]
    if parse_emf_frame(nested) is None:
        return None
    return extract_cdif_cdx(nested)


def resolve_cdx(emf, cdx, ole):
    """Best available CDX from the given sources, normalized; may be None.

    A direct blob that fails to parse falls through to the next source
    instead of suppressing the fallbacks.
    """
    if cdx is not None:
        cdx = cdx_slice(cdx)  # normalize: trim allocation padding
    if cdx is None and ole:
        cdx = cdx_slice(ole)
    if cdx is None and emf is not None:
        cdx = extract_cdif_cdx(emf)
    if cdx is None and emf is not None:
        cdx = extract_nested_metafile_cdx(emf)
    return cdx


# ---------------------------------------------------------------------------
# Windows clipboard access
# ---------------------------------------------------------------------------

def clipboard_sequence_number():
    """Windows clipboard change counter (0 on non-Windows)."""
    if not sys.platform.startswith("win"):
        return 0
    import ctypes
    return ctypes.WinDLL("user32").GetClipboardSequenceNumber()


def read_chemdraw_clipboard():
    """Return (emf_bytes, cdx_bytes, ole_bytes); each may be None."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    gdi32.GetEnhMetaFileBits.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p]
    gdi32.GetEnhMetaFileBits.restype = wintypes.UINT

    def read_hglobal(fmt):
        handle = user32.GetClipboardData(fmt)
        if not handle:
            return None
        size = kernel32.GlobalSize(handle)
        if not size:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.string_at(ptr, size)
        finally:
            kernel32.GlobalUnlock(handle)

    opened = False
    for _ in range(10):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.15)
    if not opened:
        raise inkex.AbortExtension(
            "Could not open the Windows clipboard (is another program holding "
            "it?). Please try again.")

    emf = cdx = ole = None
    try:
        fmt = user32.RegisterClipboardFormatW(CDX_CLIPBOARD_NAME)
        if fmt and user32.IsClipboardFormatAvailable(fmt):
            cdx = read_hglobal(fmt)

        if cdx is None:
            for name in OLE_CLIPBOARD_NAMES:
                fmt = user32.RegisterClipboardFormatW(name)
                if fmt and user32.IsClipboardFormatAvailable(fmt):
                    ole = read_hglobal(fmt)
                    if ole:
                        break

        if user32.IsClipboardFormatAvailable(CF_ENHMETAFILE):
            handle = user32.GetClipboardData(CF_ENHMETAFILE)
            if handle:
                size = gdi32.GetEnhMetaFileBits(handle, 0, None)
                if size:
                    buf = ctypes.create_string_buffer(size)
                    gdi32.GetEnhMetaFileBits(handle, size, buf)
                    emf = buf.raw
    finally:
        user32.CloseClipboard()
    return emf, cdx, ole


# ---------------------------------------------------------------------------
# EMF -> SVG conversion via headless Inkscape
# ---------------------------------------------------------------------------

def find_inkscape():
    """Locate the Inkscape executable for the headless EMF->SVG conversion."""
    for env in ("INKSCAPE_COMMAND", "INKSCAPE_EXE"):
        exe = os.environ.get(env)
        if exe and os.path.isfile(exe):
            return exe
    # Extensions run under Inkscape's bundled Python: inkscape.exe is a sibling.
    for name in ("inkscape.exe", "inkscape"):
        cand = os.path.join(os.path.dirname(sys.executable), name)
        if os.path.isfile(cand):
            return cand
    cand = shutil.which("inkscape")
    if cand:
        return cand
    raise inkex.AbortExtension(
        "Could not find the Inkscape executable (needed to convert the "
        "ChemDraw picture). Set the INKSCAPE_COMMAND environment variable "
        "to its full path.")


def convert_emf_to_svg(emf_bytes, cdx_bytes=None):
    """Write debug copies, convert the EMF to SVG, return the SVG path."""
    os.makedirs(DEBUG_DIR, exist_ok=True)
    emf_path = os.path.join(DEBUG_DIR, "last.emf")
    with open(emf_path, "wb") as f:
        f.write(emf_bytes)
    if cdx_bytes:
        with open(os.path.join(DEBUG_DIR, "last.cdx"), "wb") as f:
            f.write(cdx_bytes)

    svg_path = os.path.join(DEBUG_DIR, "last_converted.svg")
    if os.path.exists(svg_path):
        os.remove(svg_path)
    cmd = [find_inkscape(), emf_path,
           "--export-type=svg", "--export-filename=%s" % svg_path]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise inkex.AbortExtension("Inkscape's EMF->SVG conversion timed out.")
    if not os.path.isfile(svg_path) or os.path.getsize(svg_path) == 0:
        raise inkex.AbortExtension(
            "EMF->SVG conversion failed.\nCommand: %s\nstdout: %s\nstderr: %s"
            % (" ".join(cmd),
               proc.stdout.decode(errors="replace"),
               proc.stderr.decode(errors="replace")))
    return svg_path


# ---------------------------------------------------------------------------
# Document manipulation (all take the running extension as `ext`)
# ---------------------------------------------------------------------------

def import_svg_as_group(ext, svg_path, cdx_bytes):
    """Load a converted SVG and wrap its content in a tagged, detached group."""
    with open(svg_path, "rb") as stream:
        tree = inkex.load_svg(stream)
    root = tree.getroot()

    group = inkex.Group()
    group.set("inkscape:label", "ChemDraw drawing")
    skip = {inkex.addNS("namedview", "sodipodi"), inkex.addNS("metadata", "svg")}
    # <defs> are moved along into the group on purpose: references stay valid.
    for child in list(root):
        if not isinstance(child.tag, str) or child.tag in skip:
            continue
        group.append(child)

    try:
        ext.svg.add_namespace("chemdraw", CHEMDRAW_NS)
    except Exception:
        try:
            from lxml import etree
            etree.register_namespace("chemdraw", CHEMDRAW_NS)
        except Exception:
            pass
    inkex.NSS.setdefault("chemdraw", CHEMDRAW_NS)

    group.set(ns_attr("version"), __version__)
    if cdx_bytes:
        group.set(ns_attr("cdx"), base64.b64encode(cdx_bytes).decode("ascii"))
    return group


def randomize_ids(group):
    """Give the (attached!) group and its children document-unique ids."""
    try:
        group.set_random_ids(backlinks=True)
    except TypeError:
        group.set_random_ids()


def find_chemdraw_group_in_selection(ext):
    try:
        selected = list(ext.svg.selection.values())
    except AttributeError:
        selected = list(ext.svg.selection)
    for node in selected:
        probe = node
        while probe is not None and isinstance(probe.tag, str):
            if probe.get(ns_attr("version")) is not None:
                return probe
            probe = probe.getparent()
    return None


def replace_group(old, group):
    """Swap `old` for `group` in place, keeping transform, label and id."""
    if old.get("transform"):
        group.set("transform", old.get("transform"))
    if old.get("inkscape:label"):
        group.set("inkscape:label", old.get("inkscape:label"))
    old_id = old.get("id")
    old.replace_with(group)
    randomize_ids(group)
    if old_id:
        group.set("id", old_id)


def view_center(ext):
    """Best-effort center of the user's current view, in document units."""
    try:
        center = ext.svg.namedview.center
        cx, cy = float(center.x), float(center.y)
        if cx or cy:
            return cx, cy
    except Exception:
        pass
    # Fresh/unsaved document: fall back to the page center.
    try:
        vb = ext.svg.get_viewbox()
        if vb and vb[2]:
            return vb[0] + vb[2] / 2.0, vb[1] + vb[3] / 2.0
    except Exception:
        pass
    try:
        return (ext.svg.unittouu(ext.svg.get("width") or "0") / 2.0,
                ext.svg.unittouu(ext.svg.get("height") or "0") / 2.0)
    except Exception:
        return 0.0, 0.0


def place_at_view_center(ext, group, emf):
    """Position a freshly imported group, mapping px to document units.

    Inkscape's EMF importer emits coordinates in 96-dpi px at true physical
    size; the EMF frame tells where the content sits in that space.
    """
    scale = 1.0
    try:
        scale = float(ext.svg.unittouu("1px"))
    except Exception:
        pass

    cx, cy = view_center(ext)
    frame = parse_emf_frame(emf)
    t = inkex.Transform()
    if frame:
        ccx = (frame[0] + frame[2]) / 2.0 * EMF_UNITS_TO_PX
        ccy = (frame[1] + frame[3]) / 2.0 * EMF_UNITS_TO_PX
        t.add_translate(cx - scale * ccx, cy - scale * ccy)
    else:
        t.add_translate(cx, cy)
    if abs(scale - 1.0) > 1e-9:
        t.add_scale(scale)
    group.transform = t
