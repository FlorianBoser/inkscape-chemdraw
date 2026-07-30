# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Florian Boser
# Part of inkscape-chemdraw: https://github.com/FlorianBoser/inkscape-chemdraw
#
# chemdraw_render.ps1 - render a .cdx file to EMF via ChemDraw's COM automation.
#
# Called by chemdraw_edit.py when the user saves during an edit session. Uses
# the ChemDraw automation server (verified on ChemDraw 25, ProgID
# ChemDraw_x64.Application): Documents.Open + Document.SaveAs("*.emf"), which
# produces the same dual GDI/EMF+ metafile as ChemDraw's own export.
# (The OLE-server route, OleCreateFromFile + OleDraw, was tested and is
# rejected by ChemDraw's server - do not resurrect it.)
#
# Safety rule: never close documents or quit a ChemDraw the user is running -
# only an instance whose process this script itself spawned is cleaned up.
#
# Usage:
#   powershell -NoProfile -Sta -ExecutionPolicy Bypass -File chemdraw_render.ps1 `
#     -CdxPath in.cdx -EmfPath out.emf
# Exit code 0 and a non-empty EmfPath on success.

param(
    [Parameter(Mandatory = $true)][string]$CdxPath,
    [Parameter(Mandatory = $true)][string]$EmfPath
)

$ErrorActionPreference = "Stop"
$progids = @("ChemDraw_x64.Application", "ChemDraw.Application")

function Fail([int]$code, [string]$msg) {
    $host.UI.WriteErrorLine($msg)
    exit $code
}

$app = $null
$doc = $null
$spawnedPid = $null
try {
    $cdx = (Resolve-Path $CdxPath).Path
    if (Test-Path $EmfPath) { Remove-Item $EmfPath -Force }

    $before = @(Get-Process -Name "ChemDraw*" -ErrorAction SilentlyContinue |
                ForEach-Object { $_.Id })

    foreach ($progid in $progids) {
        try {
            $app = [System.Runtime.InteropServices.Marshal]::GetActiveObject($progid)
            break
        } catch {}
    }
    if (-not $app) {
        foreach ($progid in $progids) {
            try { $app = New-Object -ComObject $progid; break } catch {}
        }
        if ($app) {
            $after = @(Get-Process -Name "ChemDraw*" -ErrorAction SilentlyContinue |
                       ForEach-Object { $_.Id })
            $spawnedPid = @($after | Where-Object { $before -notcontains $_ }) |
                          Select-Object -First 1
        }
    }
    if (-not $app) { Fail 3 "No ChemDraw COM automation server available" }

    $fromFallback = $false
    try { $doc = $app.Documents.Open($cdx) }
    catch {
        # The document may already be open in the user's session.
        try { $doc = $app.ActiveDocument; $fromFallback = $true } catch {}
    }
    if (-not $doc) { Fail 4 "Could not open '$cdx' via ChemDraw automation" }

    if ($fromFallback) {
        # Never export a different document than the one being edited.
        $docName = $null
        try { $docName = [string]$doc.FullName } catch {
            try { $docName = [string]$doc.name } catch {}
        }
        $wanted = [System.IO.Path]::GetFileName($cdx).ToLowerInvariant()
        if (-not $docName -or
            ([System.IO.Path]::GetFileName($docName).ToLowerInvariant() -ne $wanted)) {
            Fail 5 "Active ChemDraw document ('$docName') is not '$wanted' - refusing to export"
        }
    }

    $doc.SaveAs($EmfPath)
}
catch {
    Fail 1 ("Render failed: " + $_.Exception.Message)
}
finally {
    if ($app -and $spawnedPid) {
        try { $doc.Close() } catch {}
        try { $app.Quit() } catch {}
    }
    if ($doc) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc) } catch {} }
    if ($app) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {} }
}

if ((Test-Path $EmfPath) -and ((Get-Item $EmfPath).Length -gt 0)) {
    Write-Host "OK: $EmfPath ($((Get-Item $EmfPath).Length) bytes)"
    exit 0
}
Fail 2 "SaveAs produced no output file"
