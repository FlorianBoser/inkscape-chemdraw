#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
r"""Dump every format currently on the Windows clipboard into a folder + zip.

Purpose: reverse-engineering what ChemDraw puts on the clipboard so we can
build an Inkscape paste extension. The script is READ-ONLY: it never changes
the clipboard.

Usage (on a Windows machine with ChemDraw):
  1. In ChemDraw: select your drawing and press Ctrl+C.
  2. WITHOUT copying anything else in between, run this script:
         py dump_clipboard.py
     or, if no Python is installed but Inkscape is:
         "C:\Program Files\Inkscape\bin\python.exe" dump_clipboard.py
  3. It creates  clipboard_dump_<timestamp>\  and  clipboard_dump_<timestamp>.zip
     next to this script. Attach the .zip to your bug report.

Only the Python standard library (ctypes) is used - no installs needed.
"""

import os
import platform
import shutil
import sys
import time

if os.name != "nt":
    sys.exit("This script must be run on Windows.")

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.restype = wintypes.BOOL
user32.CountClipboardFormats.restype = ctypes.c_int
user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
user32.EnumClipboardFormats.restype = wintypes.UINT
user32.GetClipboardFormatNameW.argtypes = [wintypes.UINT, wintypes.LPWSTR, ctypes.c_int]
user32.GetClipboardFormatNameW.restype = ctypes.c_int
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = ctypes.c_void_p

kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t

gdi32.GetEnhMetaFileBits.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p]
gdi32.GetEnhMetaFileBits.restype = wintypes.UINT
gdi32.GetMetaFileBitsEx.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p]
gdi32.GetMetaFileBitsEx.restype = wintypes.UINT

CF_METAFILEPICT = 3
CF_ENHMETAFILE = 14

CF_NAMES = {
    1: "CF_TEXT", 2: "CF_BITMAP", 3: "CF_METAFILEPICT", 4: "CF_SYLK",
    5: "CF_DIF", 6: "CF_TIFF", 7: "CF_OEMTEXT", 8: "CF_DIB",
    9: "CF_PALETTE", 10: "CF_PENDATA", 11: "CF_RIFF", 12: "CF_WAVE",
    13: "CF_UNICODETEXT", 14: "CF_ENHMETAFILE", 15: "CF_HDROP",
    16: "CF_LOCALE", 17: "CF_DIBV5",
    0x0080: "CF_OWNERDISPLAY", 0x0081: "CF_DSPTEXT", 0x0082: "CF_DSPBITMAP",
    0x0083: "CF_DSPMETAFILEPICT", 0x008E: "CF_DSPENHMETAFILE",
}


class METAFILEPICT(ctypes.Structure):
    _fields_ = [("mm", wintypes.LONG), ("xExt", wintypes.LONG),
                ("yExt", wintypes.LONG), ("hMF", ctypes.c_void_p)]


def format_name(fmt):
    if fmt in CF_NAMES:
        return CF_NAMES[fmt]
    buf = ctypes.create_unicode_buffer(512)
    if user32.GetClipboardFormatNameW(fmt, buf, 512) > 0:
        return buf.value
    return "unnamed_0x%04X" % fmt


def safe_name(name):
    cleaned = "".join(c if (c.isalnum() or c in "-_") else "_" for c in name)
    return cleaned[:60]


def guess_ext(fmt, name):
    if fmt == CF_ENHMETAFILE:
        return ".emf"
    if fmt == CF_METAFILEPICT:
        return ".wmf"
    low = name.lower()
    if "chemdraw interchange" in low:
        return ".cdx"
    if "png" in low:
        return ".png"
    if fmt == 13:
        return ".utf16.txt"
    if fmt in (1, 7):
        return ".txt"
    if fmt in (8, 17):
        return ".dib"
    if "html" in low:
        return ".html"
    if "rich text" in low:
        return ".rtf"
    if "svg" in low:
        return ".svg"
    return ".bin"


def get_bytes(fmt):
    """Return (data_bytes_or_None, note_string)."""
    handle = user32.GetClipboardData(fmt)
    if not handle:
        return None, ("GetClipboardData returned NULL (delayed render or error %d)"
                      % ctypes.get_last_error())

    if fmt == CF_ENHMETAFILE:
        size = gdi32.GetEnhMetaFileBits(handle, 0, None)
        if not size:
            return None, "GetEnhMetaFileBits returned size 0"
        buf = ctypes.create_string_buffer(size)
        gdi32.GetEnhMetaFileBits(handle, size, buf)
        return buf.raw, ""

    if fmt == CF_METAFILEPICT:
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None, "GlobalLock failed"
        try:
            mfp = ctypes.cast(ptr, ctypes.POINTER(METAFILEPICT)).contents
            note = "METAFILEPICT mm=%d xExt=%d yExt=%d" % (mfp.mm, mfp.xExt, mfp.yExt)
            size = gdi32.GetMetaFileBitsEx(mfp.hMF, 0, None)
            if not size:
                return None, note + " | GetMetaFileBitsEx returned size 0"
            buf = ctypes.create_string_buffer(size)
            gdi32.GetMetaFileBitsEx(mfp.hMF, size, buf)
            return buf.raw, note
        finally:
            kernel32.GlobalUnlock(handle)

    if fmt in (2, 9, 0x0082):  # CF_BITMAP, CF_PALETTE, CF_DSPBITMAP: GDI handles
        return None, "skipped (GDI object handle; CF_DIB carries the pixel data)"

    size = kernel32.GlobalSize(handle)
    if not size:
        return None, "GlobalSize returned 0 (not an HGLOBAL format?)"
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        return None, "GlobalLock failed"
    try:
        return ctypes.string_at(ptr, size), ""
    finally:
        kernel32.GlobalUnlock(handle)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    outdir = os.path.join(here, "clipboard_dump_" + stamp)
    os.makedirs(outdir, exist_ok=True)

    lines = []

    def emit(line):
        print(line)
        lines.append(line)

    emit("Windows clipboard dump  %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    emit("Python: %s" % sys.version.replace("\n", " "))
    emit("Interpreter: %s" % sys.executable)
    emit("OS: %s" % platform.platform())
    emit("")

    opened = False
    for _ in range(10):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.15)
    if not opened:
        sys.exit("ERROR: could not open the clipboard (another program is holding it). "
                 "Close other apps and retry.")

    try:
        emit("CountClipboardFormats: %d" % user32.CountClipboardFormats())
        emit("")
        fmt = 0
        idx = 0
        while True:
            fmt = user32.EnumClipboardFormats(fmt)
            if not fmt:
                break
            idx += 1
            name = format_name(fmt)
            data, note = get_bytes(fmt)
            line = "[%02d] id=0x%04X (%5d)  %s" % (idx, fmt, fmt, name)
            if data is not None:
                fname = "fmt_%02d_%05d_%s%s" % (idx, fmt, safe_name(name), guess_ext(fmt, name))
                with open(os.path.join(outdir, fname), "wb") as f:
                    f.write(data)
                head = " ".join("%02X" % b for b in data[:16])
                line += "  size=%d  head=[%s]  file=%s" % (len(data), head, fname)
            if note:
                line += "  note: " + note
            emit(line)
    finally:
        user32.CloseClipboard()

    emit("")
    emit("Please note down here what you had copied (which drawing, from which app):")
    emit("  -> ")

    with open(os.path.join(outdir, "manifest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    zip_path = shutil.make_archive(outdir, "zip",
                                   root_dir=here, base_dir=os.path.basename(outdir))
    print("")
    print("DONE. Clipboard dump written to:")
    print("  " + zip_path)


if __name__ == "__main__":
    main()
