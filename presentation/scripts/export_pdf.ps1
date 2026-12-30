# Export slides.pptx to slides.pdf and per-slide PNG previews using PowerPoint.
# Usage (from the presentation folder):  powershell -ExecutionPolicy Bypass -File scripts\export_pdf.ps1
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$src = Join-Path $here "slides.pptx"
$pdf = Join-Path $here "slides.pdf"
$preview = Join-Path $here "preview"
if (-not (Test-Path $preview)) { New-Item -ItemType Directory $preview | Out-Null }
Get-ChildItem $preview -Filter *.png -ErrorAction SilentlyContinue | Remove-Item -Force
$app = New-Object -ComObject PowerPoint.Application
try {
    $pres = $app.Presentations.Open($src, $true, $false, $false)
    $pres.SaveAs($pdf, 32)
    $i = 1
    foreach ($s in $pres.Slides) {
        $name = "slide-{0:D2}.png" -f $i
        $s.Export((Join-Path $preview $name), "PNG", 1280, 720)
        $i++
    }
    $pres.Close()
    Write-Output "exported $($i - 1) slides to $preview and $pdf"
}
finally {
    $app.Quit()
    [System.Runtime.Interopservices.Marshal]::ReleaseComObject($app) | Out-Null
}
