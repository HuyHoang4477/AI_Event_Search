param([string]$InputDoc='C:\Users\huyho\Downloads\Chuong_2_Phan_tich_va_Thiet_ke_he_thong_Da_chinh_sua.docx',[string]$OutputPdf='C:\AI_Event_Search\docs\chapter2_revision\render\chapter2.pdf')
$ErrorActionPreference='Stop'
$wordApp=New-Object -ComObject Word.Application
$wordApp.Visible=$false
$wordApp.DisplayAlerts=0
try {
 $wordDoc=$wordApp.Documents.Open($InputDoc,$false,$true)
 $wordDoc.Repaginate()
 $wordDoc.Fields.Update() | Out-Null
 $pages=$wordDoc.ComputeStatistics(2)
 $wordDoc.ExportAsFixedFormat($OutputPdf,17)
 Write-Output "Pages: $pages"
 $wordDoc.Close(0)
} finally {
 $wordApp.Quit()
 [System.Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp) | Out-Null
}
