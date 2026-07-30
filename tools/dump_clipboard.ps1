# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
# Dump every format currently on the Windows clipboard into a folder + zip.
# (Fallback for machines without Python - does the same as dump_clipboard.py.)
#
# Usage:
#   1. In ChemDraw: select your drawing, press Ctrl+C.
#   2. Without copying anything else, run in a PowerShell window:
#        powershell -ExecutionPolicy Bypass -File dump_clipboard.ps1
#      (or right-click the file > "Run with PowerShell")
#   3. The clipboard_dump_<timestamp>.zip next to this script is the result;
#      attach it to your bug report.
#
# Read-only: the clipboard is never modified.

$ErrorActionPreference = "Stop"

$src = @'
using System;
using System.IO;
using System.Text;
using System.Runtime.InteropServices;

public static class ClipDump
{
    [DllImport("user32.dll", SetLastError = true)] static extern bool OpenClipboard(IntPtr hWnd);
    [DllImport("user32.dll")] static extern bool CloseClipboard();
    [DllImport("user32.dll", SetLastError = true)] static extern uint EnumClipboardFormats(uint format);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClipboardFormatName(uint format, StringBuilder name, int maxCount);
    [DllImport("user32.dll", SetLastError = true)] static extern IntPtr GetClipboardData(uint format);
    [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr GlobalLock(IntPtr hMem);
    [DllImport("kernel32.dll")] static extern bool GlobalUnlock(IntPtr hMem);
    [DllImport("kernel32.dll")] static extern UIntPtr GlobalSize(IntPtr hMem);
    [DllImport("gdi32.dll")] static extern uint GetEnhMetaFileBits(IntPtr hemf, uint cb, byte[] buf);
    [DllImport("gdi32.dll")] static extern uint GetMetaFileBitsEx(IntPtr hmf, uint cb, byte[] buf);

    [StructLayout(LayoutKind.Sequential)]
    struct METAFILEPICT { public int mm; public int xExt; public int yExt; public IntPtr hMF; }

    static string FormatName(uint fmt)
    {
        switch (fmt)
        {
            case 1: return "CF_TEXT"; case 2: return "CF_BITMAP"; case 3: return "CF_METAFILEPICT";
            case 4: return "CF_SYLK"; case 5: return "CF_DIF"; case 6: return "CF_TIFF";
            case 7: return "CF_OEMTEXT"; case 8: return "CF_DIB"; case 9: return "CF_PALETTE";
            case 10: return "CF_PENDATA"; case 11: return "CF_RIFF"; case 12: return "CF_WAVE";
            case 13: return "CF_UNICODETEXT"; case 14: return "CF_ENHMETAFILE"; case 15: return "CF_HDROP";
            case 16: return "CF_LOCALE"; case 17: return "CF_DIBV5";
            case 0x0080: return "CF_OWNERDISPLAY"; case 0x0081: return "CF_DSPTEXT";
            case 0x0082: return "CF_DSPBITMAP"; case 0x0083: return "CF_DSPMETAFILEPICT";
            case 0x008E: return "CF_DSPENHMETAFILE";
        }
        StringBuilder sb = new StringBuilder(512);
        if (GetClipboardFormatName(fmt, sb, 512) > 0) return sb.ToString();
        return "unnamed_0x" + fmt.ToString("X4");
    }

    static string Safe(string s)
    {
        StringBuilder sb = new StringBuilder();
        foreach (char c in s) sb.Append((char.IsLetterOrDigit(c) || c == '-' || c == '_') ? c : '_');
        string r = sb.ToString();
        return r.Length > 60 ? r.Substring(0, 60) : r;
    }

    static string Ext(uint fmt, string name)
    {
        if (fmt == 14) return ".emf";
        if (fmt == 3) return ".wmf";
        string n = name.ToLowerInvariant();
        if (n.Contains("chemdraw interchange")) return ".cdx";
        if (n.Contains("png")) return ".png";
        if (fmt == 13) return ".utf16.txt";
        if (fmt == 1 || fmt == 7) return ".txt";
        if (fmt == 8 || fmt == 17) return ".dib";
        if (n.Contains("html")) return ".html";
        if (n.Contains("rich text")) return ".rtf";
        if (n.Contains("svg")) return ".svg";
        return ".bin";
    }

    static string Head(byte[] d)
    {
        int n = Math.Min(16, d.Length);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) { sb.Append(d[i].ToString("X2")); sb.Append(' '); }
        return sb.ToString().TrimEnd();
    }

    static byte[] GetBytes(uint fmt, ref string note)
    {
        IntPtr h = GetClipboardData(fmt);
        if (h == IntPtr.Zero)
        {
            note = "GetClipboardData returned NULL (delayed render or error " + Marshal.GetLastWin32Error() + ")";
            return null;
        }
        if (fmt == 14)
        {
            uint size = GetEnhMetaFileBits(h, 0, null);
            if (size == 0) { note = "GetEnhMetaFileBits returned size 0"; return null; }
            byte[] buf = new byte[size];
            GetEnhMetaFileBits(h, size, buf);
            return buf;
        }
        if (fmt == 3)
        {
            IntPtr p = GlobalLock(h);
            if (p == IntPtr.Zero) { note = "GlobalLock failed"; return null; }
            try
            {
                METAFILEPICT mfp = (METAFILEPICT)Marshal.PtrToStructure(p, typeof(METAFILEPICT));
                note = "METAFILEPICT mm=" + mfp.mm + " xExt=" + mfp.xExt + " yExt=" + mfp.yExt;
                uint size = GetMetaFileBitsEx(mfp.hMF, 0, null);
                if (size == 0) { note += " | GetMetaFileBitsEx returned size 0"; return null; }
                byte[] buf = new byte[size];
                GetMetaFileBitsEx(mfp.hMF, size, buf);
                return buf;
            }
            finally { GlobalUnlock(h); }
        }
        if (fmt == 2 || fmt == 9 || fmt == 0x0082)
        {
            note = "skipped (GDI object handle; CF_DIB carries the pixel data)";
            return null;
        }
        ulong gsize = GlobalSize(h).ToUInt64();
        if (gsize == 0) { note = "GlobalSize returned 0 (not an HGLOBAL format?)"; return null; }
        IntPtr ptr = GlobalLock(h);
        if (ptr == IntPtr.Zero) { note = "GlobalLock failed"; return null; }
        try
        {
            byte[] buf = new byte[gsize];
            Marshal.Copy(ptr, buf, 0, (int)gsize);
            return buf;
        }
        finally { GlobalUnlock(h); }
    }

    public static void Dump(string outDir)
    {
        Directory.CreateDirectory(outDir);
        StringBuilder manifest = new StringBuilder();
        manifest.AppendLine("Windows clipboard dump  " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
        manifest.AppendLine("Dumper: PowerShell/C#   OS: " + Environment.OSVersion);
        manifest.AppendLine();
        bool opened = false;
        for (int i = 0; i < 10; i++)
        {
            if (OpenClipboard(IntPtr.Zero)) { opened = true; break; }
            System.Threading.Thread.Sleep(150);
        }
        if (!opened) throw new Exception("Could not open the clipboard (held by another program?)");
        try
        {
            uint fmt = 0; int idx = 0;
            while ((fmt = EnumClipboardFormats(fmt)) != 0)
            {
                idx++;
                string name = FormatName(fmt);
                string note = "";
                byte[] data = GetBytes(fmt, ref note);
                string line = string.Format("[{0:D2}] id=0x{1:X4} ({1,5})  {2}", idx, fmt, name);
                if (data != null)
                {
                    string fn = string.Format("fmt_{0:D2}_{1:D5}_{2}{3}", idx, fmt, Safe(name), Ext(fmt, name));
                    File.WriteAllBytes(Path.Combine(outDir, fn), data);
                    line += "  size=" + data.Length + "  head=[" + Head(data) + "]  file=" + fn;
                }
                if (note.Length > 0) line += "  note: " + note;
                manifest.AppendLine(line);
                Console.WriteLine(line);
            }
        }
        finally { CloseClipboard(); }
        manifest.AppendLine();
        manifest.AppendLine("Please note down here what you had copied (which drawing, from which app):");
        manifest.AppendLine("  -> ");
        File.WriteAllText(Path.Combine(outDir, "manifest.txt"), manifest.ToString());
    }
}
'@

Add-Type -TypeDefinition $src -Language CSharp

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dir = Join-Path $here ("clipboard_dump_" + $stamp)

[ClipDump]::Dump($dir)

Compress-Archive -Path $dir -DestinationPath ($dir + ".zip") -Force
Write-Host ""
Write-Host ("DONE. Clipboard dump written to: " + $dir + ".zip")
Read-Host "Press Enter to close"
