param([string]$Docx, [string]$Pdf)
$ErrorActionPreference = "Stop"
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0
try {
  $d = $w.Documents.Open($Docx, $false, $true)
  Write-Output ("PARAGRAPHS=" + $d.Paragraphs.Count + " TABLES=" + $d.Tables.Count + " WORDS=" + $d.Words.Count + " PAGES=" + $d.ComputeStatistics(2))
  $d.ExportAsFixedFormat($Pdf, 17)
  $d.Close($false)
} finally { $w.Quit() }
