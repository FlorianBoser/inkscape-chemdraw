# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
# probe_chemdraw_automation.ps1 - one-time diagnostic for the "update on save"
# feature of inkscape-chemdraw. Tests which ChemDraw automation routes exist
# on this machine: COM application object, and OLE-server rendering.
#
# Usage (from this folder, with torture_test.cdx present):
#   powershell -ExecutionPolicy Bypass -File probe_chemdraw_automation.ps1
# ChemDraw may briefly start (possibly invisibly) during the test - that is
# expected. Attach probe_report.txt and the probe_out folder to your bug report.

param([string]$SamplePath = ".\torture_test.cdx")

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$report = Join-Path $here "probe_report.txt"
$outDir = Join-Path $here "probe_out"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
"" | Set-Content $report

function Log([string]$msg) {
    Write-Host $msg
    Add-Content -Path $report -Value $msg
}

Log "ChemDraw automation probe  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Log "OS: $([Environment]::OSVersion.VersionString)   PS: $($PSVersionTable.PSVersion)"
Log ""

# --- Section 1: registry survey -------------------------------------------
Log "== Registry: ProgIDs containing 'ChemDraw' =="
try {
    Get-ChildItem Registry::HKEY_CLASSES_ROOT |
        Where-Object { $_.PSChildName -match 'ChemDraw' } |
        ForEach-Object { Log ("  " + $_.PSChildName) }
} catch { Log "  registry scan failed: $($_.Exception.Message)" }

Log ""
Log "== Registry: .cdx association =="
try {
    $assoc = (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\.cdx" -ErrorAction Stop)."(default)"
    Log "  .cdx -> $assoc"
    $cmd = (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\$assoc\shell\open\command" -ErrorAction Stop)."(default)"
    Log "  open command: $cmd"
    $clsid = (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\$assoc\CLSID" -ErrorAction SilentlyContinue)."(default)"
    if ($clsid) { Log "  CLSID: $clsid" }
} catch { Log "  association lookup failed: $($_.Exception.Message)" }

# --- Section 2: COM application automation --------------------------------
Log ""
Log "== COM automation =="
$sample = $null
if (Test-Path $SamplePath) { $sample = (Resolve-Path $SamplePath).Path }
if (-not $sample) { Log "  NOTE: sample file '$SamplePath' not found - COM export tests will be skipped" }

$progids = @("ChemDraw.Application", "ChemDraw_x64.Application",
             "ChemDrawAPI.Application", "ChemDraw.Application.25")
foreach ($pid_ in $progids) {
    Log ""
    Log "-- ProgID: $pid_"
    $app = $null
    try {
        $app = New-Object -ComObject $pid_
        Log "   CREATED OK: $($app.GetType().FullName)"
    } catch {
        Log "   not available: $($_.Exception.Message)"
        continue
    }
    try {
        $members = ($app | Get-Member -ErrorAction Stop | Select-Object -First 40 |
                    Format-Table -AutoSize | Out-String) -split "`n"
        foreach ($m in $members) { if ($m.Trim()) { Log ("   | " + $m.TrimEnd()) } }
    } catch { Log "   Get-Member failed: $($_.Exception.Message)" }

    if ($sample) {
        $doc = $null
        try {
            $doc = $app.Documents.Open($sample)
            Log "   Documents.Open: OK ($($doc.GetType().FullName))"
        } catch { Log "   Documents.Open failed: $($_.Exception.Message)" }
        if ($doc) {
            foreach ($ext in @("emf", "svg", "png")) {
                $dest = Join-Path $outDir ("com_export_" + ($pid_ -replace '[^A-Za-z0-9]', '_') + "." + $ext)
                try {
                    $doc.SaveAs($dest)
                    if (Test-Path $dest) {
                        Log "   SaveAs ${ext}: OK ($((Get-Item $dest).Length) bytes)"
                    } else { Log "   SaveAs ${ext}: no error, but no file" }
                } catch { Log "   SaveAs ${ext} failed: $($_.Exception.Message)" }
            }
            try { $doc.Close() } catch {}
        }
    }
    try { $app.Quit() } catch {}
    try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {}
}

# --- Section 3: OLE-server rendering (what Word uses) ----------------------
Log ""
Log "== OLE render (OleCreateFromFile + OleDraw) =="
$src = @'
using System;
using System.Runtime.InteropServices;

public static class OleRenderProbe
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

    public static void Render(string cdxPath, string emfPath, int widthHM, int heightHM)
    {
        int hr = OleInitialize(IntPtr.Zero);
        if (hr < 0 && (uint)hr != 0x80010106) Marshal.ThrowExceptionForHR(hr);
        object obj = null; IStorage stg = null;
        IntPtr refDC = IntPtr.Zero, metaDC = IntPtr.Zero, hemf = IntPtr.Zero;
        try
        {
            Marshal.ThrowExceptionForHR(StgCreateDocfile(null, 0x04001012, 0, out stg));
            Guid clsidNull = Guid.Empty;
            Guid iidIUnknown = new Guid("00000000-0000-0000-C000-000000000046");
            Marshal.ThrowExceptionForHR(OleCreateFromFile(
                ref clsidNull, cdxPath, ref iidIUnknown, 1, IntPtr.Zero,
                IntPtr.Zero, stg, out obj));
            Marshal.ThrowExceptionForHR(OleRun(obj));
            refDC = GetDC(IntPtr.Zero);
            RECT frame = new RECT(); frame.right = widthHM; frame.bottom = heightHM;
            RECT bounds = new RECT();
            bounds.right = (int)((long)widthHM * GetDeviceCaps(refDC, 88) / 2540);
            bounds.bottom = (int)((long)heightHM * GetDeviceCaps(refDC, 90) / 2540);
            metaDC = CreateEnhMetaFile(refDC, emfPath, ref frame, null);
            if (metaDC == IntPtr.Zero) throw new Exception("CreateEnhMetaFile failed");
            Marshal.ThrowExceptionForHR(OleDraw(obj, 1, metaDC, ref bounds));
            hemf = CloseEnhMetaFile(metaDC); metaDC = IntPtr.Zero;
            if (hemf == IntPtr.Zero) throw new Exception("CloseEnhMetaFile failed");
        }
        finally
        {
            if (hemf != IntPtr.Zero) DeleteEnhMetaFile(hemf);
            if (metaDC != IntPtr.Zero) { IntPtr h = CloseEnhMetaFile(metaDC); if (h != IntPtr.Zero) DeleteEnhMetaFile(h); }
            if (refDC != IntPtr.Zero) ReleaseDC(IntPtr.Zero, refDC);
            if (obj != null) Marshal.ReleaseComObject(obj);
            if (stg != null) Marshal.ReleaseComObject(stg);
            OleUninitialize();
        }
    }
}
'@

if ($sample) {
    try {
        Add-Type -TypeDefinition $src -Language CSharp
        $dest = Join-Path $outDir "oledraw_render.emf"
        # torture_test extent: 522.4 x 409 pt -> HIMETRIC (0.01 mm)
        [OleRenderProbe]::Render($sample, $dest, 18428, 14428)
        if (Test-Path $dest) {
            Log "  OLE render: OK ($((Get-Item $dest).Length) bytes) -> $dest"
        } else { Log "  OLE render: no error, but no output file" }
    } catch {
        Log "  OLE render FAILED: $($_.Exception.Message)"
    }
} else {
    Log "  skipped (no sample file)"
}

Log ""
Log "DONE. Results: probe_report.txt and the probe_out folder - attach both to your bug report."
Read-Host "Press Enter to close"
