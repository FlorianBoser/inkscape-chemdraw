# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
# chemdraw_render.ps1 - render a .cdx file to EMF via ChemDraw's OLE server.
#
# Part of inkscape-chemdraw. Called by chemdraw_edit.py when the user saves
# in ChemDraw: this uses the same OLE machinery Word uses to draw embedded
# ChemDraw objects (OleCreateFromFile + OleDraw into an EMF device context).
#
# Usage:
#   powershell -NoProfile -Sta -ExecutionPolicy Bypass -File chemdraw_render.ps1 `
#     -CdxPath in.cdx -EmfPath out.emf -WidthHM 18428 -HeightHM 14428
# Width/height are the drawing extent in HIMETRIC units (0.01 mm).
# Exit code 0 and a non-empty EmfPath on success.

param(
    [Parameter(Mandatory = $true)][string]$CdxPath,
    [Parameter(Mandatory = $true)][string]$EmfPath,
    [Parameter(Mandatory = $true)][int]$WidthHM,
    [Parameter(Mandatory = $true)][int]$HeightHM
)

$ErrorActionPreference = "Stop"

$src = @'
using System;
using System.Runtime.InteropServices;

public static class OleRender
{
    [ComImport, Guid("0000000b-0000-0000-C000-000000000046"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IStorage { }

    [DllImport("ole32.dll")] static extern int OleInitialize(IntPtr pvReserved);
    [DllImport("ole32.dll")] static extern void OleUninitialize();
    [DllImport("ole32.dll")] static extern int StgCreateDocfile(
        [MarshalAs(UnmanagedType.LPWStr)] string pwcsName, uint grfMode,
        uint reserved, out IStorage ppstgOpen);
    [DllImport("ole32.dll")] static extern int OleCreateFromFile(
        ref Guid rclsid, [MarshalAs(UnmanagedType.LPWStr)] string lpszFileName,
        ref Guid riid, uint renderopt, IntPtr pFormatEtc, IntPtr pClientSite,
        IStorage pStg, [MarshalAs(UnmanagedType.IUnknown)] out object ppvObj);
    [DllImport("ole32.dll")] static extern int OleRun(
        [MarshalAs(UnmanagedType.IUnknown)] object pUnknown);
    [DllImport("ole32.dll")] static extern int OleDraw(
        [MarshalAs(UnmanagedType.IUnknown)] object pUnk, uint dwAspect,
        IntPtr hdcDraw, ref RECT lprcBounds);

    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr hwnd, IntPtr hdc);
    [DllImport("gdi32.dll")] static extern int GetDeviceCaps(IntPtr hdc, int index);
    [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] static extern IntPtr
        CreateEnhMetaFile(IntPtr hdcRef, string lpFilename, ref RECT lpRect,
                          string lpDescription);
    [DllImport("gdi32.dll")] static extern IntPtr CloseEnhMetaFile(IntPtr hdc);
    [DllImport("gdi32.dll")] static extern bool DeleteEnhMetaFile(IntPtr hemf);

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int left, top, right, bottom; }

    const uint STGM = 0x00001012 | 0x04000000; // CREATE|READWRITE|SHARE_EXCLUSIVE|DELETEONRELEASE
    const uint OLERENDER_DRAW = 1;
    const uint DVASPECT_CONTENT = 1;
    const int LOGPIXELSX = 88, LOGPIXELSY = 90;

    public static void Render(string cdxPath, string emfPath, int widthHM, int heightHM)
    {
        int hr = OleInitialize(IntPtr.Zero);
        if (hr < 0 && (uint)hr != 0x80010106) // RPC_E_CHANGED_MODE: proceed
            Marshal.ThrowExceptionForHR(hr);

        object obj = null;
        IStorage stg = null;
        IntPtr refDC = IntPtr.Zero, metaDC = IntPtr.Zero, hemf = IntPtr.Zero;
        try
        {
            Marshal.ThrowExceptionForHR(StgCreateDocfile(null, STGM, 0, out stg));

            Guid clsidNull = Guid.Empty;
            Guid iidIUnknown = new Guid("00000000-0000-0000-C000-000000000046");
            Marshal.ThrowExceptionForHR(OleCreateFromFile(
                ref clsidNull, cdxPath, ref iidIUnknown, OLERENDER_DRAW,
                IntPtr.Zero, IntPtr.Zero, stg, out obj));
            Marshal.ThrowExceptionForHR(OleRun(obj));

            refDC = GetDC(IntPtr.Zero);
            int dpiX = GetDeviceCaps(refDC, LOGPIXELSX);
            int dpiY = GetDeviceCaps(refDC, LOGPIXELSY);

            RECT frame = new RECT();       // HIMETRIC (0.01 mm)
            frame.right = widthHM; frame.bottom = heightHM;
            RECT bounds = new RECT();      // logical units = ref-device pixels
            bounds.right = (int)((long)widthHM * dpiX / 2540);
            bounds.bottom = (int)((long)heightHM * dpiY / 2540);
            if (bounds.right < 1) bounds.right = 1;
            if (bounds.bottom < 1) bounds.bottom = 1;

            metaDC = CreateEnhMetaFile(refDC, emfPath, ref frame, null);
            if (metaDC == IntPtr.Zero)
                throw new Exception("CreateEnhMetaFile failed");
            Marshal.ThrowExceptionForHR(OleDraw(obj, DVASPECT_CONTENT, metaDC, ref bounds));
            hemf = CloseEnhMetaFile(metaDC);
            metaDC = IntPtr.Zero;
            if (hemf == IntPtr.Zero)
                throw new Exception("CloseEnhMetaFile failed");
        }
        finally
        {
            if (hemf != IntPtr.Zero) DeleteEnhMetaFile(hemf); // file already on disk
            if (metaDC != IntPtr.Zero) { IntPtr h = CloseEnhMetaFile(metaDC); if (h != IntPtr.Zero) DeleteEnhMetaFile(h); }
            if (refDC != IntPtr.Zero) ReleaseDC(IntPtr.Zero, refDC);
            if (obj != null) Marshal.ReleaseComObject(obj);
            if (stg != null) Marshal.ReleaseComObject(stg);
            OleUninitialize();
        }
    }
}
'@

try {
    Add-Type -TypeDefinition $src -Language CSharp
    $cdx = (Resolve-Path $CdxPath).Path
    [OleRender]::Render($cdx, $EmfPath, $WidthHM, $HeightHM)
    if ((Test-Path $EmfPath) -and ((Get-Item $EmfPath).Length -gt 0)) {
        Write-Host "OK: $EmfPath ($((Get-Item $EmfPath).Length) bytes)"
        exit 0
    }
    Write-Error "Render produced no output file"
    exit 2
}
catch {
    Write-Error ("Render failed: " + $_.Exception.Message)
    exit 1
}
