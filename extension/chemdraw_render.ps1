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
# Safety rule: if ChemDraw was already running (the user's editing session),
# this script must not close documents or quit the application - it only
# cleans up instances it started itself.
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

try {
    $cdx = (Resolve-Path $CdxPath).Path
    if (Test-Path $EmfPath) { Remove-Item $EmfPath -Force }

    $preExisting = @(Get-Process -Name "ChemDraw*" -ErrorAction SilentlyContinue).Count -gt 0

    $app = $null
    foreach ($progid in $progids) {
        try {
            $app = [System.Runtime.InteropServices.Marshal]::GetActiveObject($progid)
            break
        } catch {}
    }
    if (-not $app) {
        foreach ($progid in $progids) {
            try {
                $app = New-Object -ComObject $progid
                break
            } catch {}
        }
    }
    if (-not $app) {
        Write-Error "No ChemDraw COM automation server available"
        exit 3
    }

    $doc = $null
    try { $doc = $app.Documents.Open($cdx) }
    catch {
        # The document may already be open in the user's session.
        try { $doc = $app.ActiveDocument } catch {}
    }
    if (-not $doc) {
        Write-Error "Could not open $cdx via ChemDraw automation"
        exit 4
    }

    $doc.SaveAs($EmfPath)

    if (-not $preExisting) {
        try { $doc.Close() } catch {}
        try { $app.Quit() } catch {}
    }
    try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {}

    if ((Test-Path $EmfPath) -and ((Get-Item $EmfPath).Length -gt 0)) {
        Write-Host "OK: $EmfPath ($((Get-Item $EmfPath).Length) bytes)"
        exit 0
    }
    Write-Error "SaveAs produced no output file"
    exit 2
}
catch {
    Write-Error ("Render failed: " + $_.Exception.Message)
    exit 1
}
