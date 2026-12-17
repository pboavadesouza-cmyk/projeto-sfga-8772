$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktop = [Environment]::GetFolderPath("Desktop")
foreach ($antigo in @("Gestão Administrativa.lnk", "Sistema de faturamento e gestão administrativa.lnk")) {
    $caminho = Join-Path $desktop $antigo
    if (Test-Path -LiteralPath $caminho) { Remove-Item -LiteralPath $caminho }
}
$atalho = Join-Path $desktop "Projeto SFGA-8772.lnk"
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($atalho)
$lnk.TargetPath = Join-Path $base ".venv\Scripts\pythonw.exe"
$lnk.Arguments = '"' + (Join-Path $base "janela.pyw") + '"'
$lnk.WorkingDirectory = $base
$lnk.Description = "Projeto SFGA-8772"
$lnk.Save()
