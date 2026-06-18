docker build -t anarcoiris:latest .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host ""
Write-Host "Imagen anarcoiris:latest lista."
Write-Host "Anade bin\ al PATH y usa: anarcoiris.cmd help"
