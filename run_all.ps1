param(
    [string]$Loops = "",
    [string[]]$MatchNames = @("Rhoda", "Armand")
)

$ErrorActionPreference = "Stop"
Set-Location "D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"

Write-Host "=== [1/6] Merging Geni GEDCOM exports ===" -ForegroundColor Cyan
python step1_merge_geni.py

Write-Host "=== [2/6] Importing Geni descendant PDFs ===" -ForegroundColor Cyan
python step1b_import_pdfs.py

Write-Host "=== [3/6] Linking bridges & deduplicating families ===" -ForegroundColor Cyan
python step1c_link_bridges.py

Write-Host "=== [4/6] Auditing tree & building full generational SVG ===" -ForegroundColor Cyan
python step2_audit_tree.py
python step3_build_svg.py
dot -Tsvg family_network.dot -o family_tree_generational.svg

Write-Host "=== [5/6] Detecting dual relationships & pedigree loops ===" -ForegroundColor Cyan
python step4_dual_relations.py

if (-not $Loops) {
    $blocks = (Get-Content dual_relationships_report.txt -Raw) -split "`r?`n`r?`n" | Where-Object {
        $b = $_
        ($MatchNames | Where-Object { $b -notmatch $_ }).Count -eq 0
    }
    $autoIds = @()
    foreach ($b in $blocks) {
        if ($b -match "^Loop #(\d+)") { $autoIds += "close:$($matches[1])" }
        elseif ($b -match "^Pedigree Loop #(\d+)") { $autoIds += "pedigree:$($matches[1])" }
        elseif ($b -match "^Flagged Loop #(\d+)") { $autoIds += "flagged:$($matches[1])" }
    }
    $Loops = ($autoIds | Select-Object -First 3) -join ","
    Write-Host "Auto-selected top matching loops ($($MatchNames -join ' + ')): $Loops" -ForegroundColor Yellow
}

Write-Host "=== [6/6] Rendering loops ($Loops) in Gold, Purple, Green + Amber stem ===" -ForegroundColor Cyan
python step5_highlight_loops.py --loops "$Loops"
dot -Tsvg family_tree_highlighted.dot -o rhoda_armand_top3_loops.svg

Write-Host "`nALL DONE! Generated:" -ForegroundColor Green
Write-Host "  - dual_relationships_report.txt"
Write-Host "  - family_tree_generational.svg"
Write-Host "  - rhoda_armand_top3_loops.svg (Loops: $Loops)"
