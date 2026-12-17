<#
.SYNOPSIS
    Generates the curated trunk-and-branch SVG and <=100 KB 16-color PNG connection diagrams
    from merged_geni_master.ged and dual_relationships_report.txt.
#>
param(
    [int]$Width = 3400,
    [double]$MaxKb = 100.0
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== [1/4] Rendering Parents (Rhoda & Armand) Top 6 Loops ===" -ForegroundColor Cyan
py step5_highlight_loops.py `
  --loops "parents:6" `
  --out-dot "parents_top6_loops.dot" `
  --legend `
  --png `
  --width $Width `
  --max-kb $MaxKb

Write-Host "=== [2/4] Rendering Sam Klein <-> Lorna Feldman (Excluding Armand & Rhoda) ===" -ForegroundColor Cyan
py find_connection.py `
  --person1 "Sam Klein" `
  --person2 "Lorna Feldman" `
  --exclude-marriage "Armand Chesler, Rhoda Corde" `
  --routes "1,2,3,4,5,6" `
  --branch-order "Klein,Kohn,Corde,Fuchs,Chesler,Czesler,Shifrin,Schiff,Feldman" `
  --include-focal `
  --legend `
  --png `
  --width $Width `
  --max-kb $MaxKb `
  --render-svg "sam_klein_to_lorna.svg"

Write-Host "=== [3/4] Rendering David's 5 Distinct Branches to Shifrin / Schiff ===" -ForegroundColor Cyan
py render_5_shifrin_branches.py `
  --legend `
  --png `
  --width $Width `
  --max-kb $MaxKb

Write-Host "=== [4/4] Rendering Joseph Norman Feldman <-> Rose Zarin (Non-Chesler Bridges) ===" -ForegroundColor Cyan
py find_connection.py `
  --person1 "Joseph Norman Feldman" `
  --person2 "Rose Zarin" `
  --exclude-marriage "Rose Zarin, Benjamin Chesler" `
  --exclude-marriage "Seena Florence Chesler, Joseph Norman Feldman" `
  --exclude-surname "Chesler" `
  --exclude-surname "Czesler" `
  --routes "1,2,3" `
  --branch-order "Feldman,Schiff,Shifrin,Schifrin,Frankenthal,Vinegar,Trespel,Sied,Milstein,Alles,Rolnick,Weisberg,Newman,Reiser,Fried,Zarin" `
  --legend `
  --png `
  --width $Width `
  --max-kb $MaxKb `
  --render-svg "feldman_to_zarin.svg"

Write-Host "`nAll curated SVG and <= $MaxKb KB 16-color PNG diagrams generated." -ForegroundColor Green