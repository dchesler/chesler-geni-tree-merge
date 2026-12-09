param(
    [string]$MainPerson = "David Scott Chesler",
    [string]$Loops = ""
)

$ErrorActionPreference = "Stop"
Set-Location "D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
$env:GENI_MAIN_PERSON = $MainPerson

Write-Host "=== [1/6] Merging Geni GEDCOM exports ===" -ForegroundColor Cyan
python step1_merge_geni.py

Write-Host "=== [2/6] Importing Geni descendant PDFs ===" -ForegroundColor Cyan
python step1b_import_pdfs.py

Write-Host "=== [3/6] Linking bridges & deduplicating families ===" -ForegroundColor Cyan
python step1c_link_bridges.py

Write-Host "=== [4/6] Auditing tree & building full generational SVG (anchored on $MainPerson's oldest sibling) ===" -ForegroundColor Cyan
python step2_audit_tree.py
python step3_build_svg.py --main-person "$MainPerson"
dot -Tsvg family_network.dot -o family_tree_generational.svg

Write-Host "=== [5/6] Detecting dual relationships & pedigree loops (Main: $MainPerson) ===" -ForegroundColor Cyan
python step4_dual_relations.py --main-person "$MainPerson"

# Resolve MainPerson's parents from merged_geni_master.ged to auto-select their top 3 loops
$parentPair = python -c "from gedcom_io import parse_gedcom; from anchor_utils import resolve_main_context; c = resolve_main_context(parse_gedcom('merged_geni_master.ged'), '$MainPerson'); print(c['father_name'].split()[0] + '|' + c['mother_name'].split()[0])"
$p1, $p2 = $parentPair.Split("|")

$reportBlocks = (Get-Content dual_relationships_report.txt -Raw) -split "`r?`n`r?`n"

if (-not $Loops -and $p1 -and $p2) {
    $parentBlocks = $reportBlocks | Where-Object { $_ -match [regex]::Escape($p1) -and $_ -match [regex]::Escape($p2) }
    $autoIds = @()
    foreach ($b in $parentBlocks) {
        if ($b -match "^Loop #(\d+)") { $autoIds += "close:$($matches[1])" }
        elseif ($b -match "^Pedigree Loop #(\d+)") { $autoIds += "pedigree:$($matches[1])" }
        elseif ($b -match "^Flagged Loop #(\d+)") { $autoIds += "flagged:$($matches[1])" }
    }
    $Loops = ($autoIds | Select-Object -First 3) -join ","
}

if ($Loops) {
    Write-Host "=== [6a/6] Rendering $p1 & $p2 top 3 loops ($Loops) ===" -ForegroundColor Cyan
    python step5_highlight_loops.py --main-person "$MainPerson" --loops "$Loops" --out-dot "family_tree_highlighted.dot"
    dot -Tsvg family_tree_highlighted.dot -o rhoda_armand_top3_loops.svg
}

# Also render Ann's Gillespie <-> Joy diamond loop into its own ann_diamond.dot / ann_diamond.svg
$annBlock = $reportBlocks | Where-Object { $_ -match "Gillespie" -and $_ -match "Joy" } | Select-Object -First 1
if ($annBlock -match "^Loop #(\d+)") {
    $annId = "close:$($matches[1])"
    Write-Host "=== [6b/6] Rendering Ann's diamond loop ($annId) -> ann_diamond.dot / ann_diamond.svg ===" -ForegroundColor Cyan
    python step5_highlight_loops.py --main-person "$MainPerson" --loops "$annId" --out-dot "ann_diamond.dot"
    dot -Tsvg ann_diamond.dot -o ann_diamond.svg
}

Write-Host "`nALL DONE! Generated:" -ForegroundColor Green
Write-Host "  - dual_relationships_report.txt"
Write-Host "  - family_tree_generational.svg"
Write-Host "  - rhoda_armand_top3_loops.svg (Loops: $Loops)"
Write-Host "  - ann_diamond.dot / ann_diamond.svg"

python curve_svg_arcs.py ann_diamond.svg
python curve_svg_arcs.py rhoda_armand_top3_loops.svg
python find_diamonds.py --ged "merged_geni_master.ged"


python draw_diamonds.py --ged "merged_geni_master.ged" --out-prefix "diamond"


python cousin_weddings_dossier.py --ged "merged_geni_master.ged" --out "cousin_weddings_dossier.txt"


python degree_counts.py --ged "merged_geni_master.ged" --main-person "$MainPerson" --out "degrees_of_separation.txt"

