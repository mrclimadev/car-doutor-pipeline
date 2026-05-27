# run_pipeline.ps1 — Executa o pipeline completo antes do hackathon
# Uso: .\run_pipeline.ps1 -BucketName "car-doutor-geodata" -Region "us-east-1"
# Tempo estimado: 2-4 horas (depende da internet e do tamanho das bases)

param(
    [Parameter(Mandatory=$true)]
    [string]$BucketName,

    [string]$Region = "us-east-1",

    [switch]$DryRun
)

$env:S3_BUCKET = $BucketName
$env:AWS_REGION = $Region

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  CAR Doutor — Pipeline de Dados" -ForegroundColor Cyan
Write-Host "  Bucket: s3://$BucketName/bases/mt/" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan

# Verificar credenciais AWS
Write-Host "`n[0/4] Verificando credenciais AWS..." -ForegroundColor Yellow
aws sts get-caller-identity
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERRO: Credenciais AWS não configuradas. Execute 'aws configure'." -ForegroundColor Red
    exit 1
}

# Passo 1: Downloads
Write-Host "`n[1/4] Baixando bases geoespaciais..." -ForegroundColor Yellow
Write-Host "      (SICAR requer download manual — siga as instruções impressas)" -ForegroundColor Gray
python download_bases.py --all
if ($LASTEXITCODE -ne 0) { Write-Host "Aviso: alguns downloads falharam, verifique logs/download.log" -ForegroundColor Yellow }

# Passo 2a: Converter vetores para GeoParquet
Write-Host "`n[2/4] Convertendo vetores para GeoParquet..." -ForegroundColor Yellow
python convert_to_parquet.py --all --validate
if ($LASTEXITCODE -ne 0) { Write-Host "Aviso: verifique logs/convert_vector.log" -ForegroundColor Yellow }

# Passo 2b: Converter rasters para COG
Write-Host "`n[3/4] Convertendo rasters para COG..." -ForegroundColor Yellow
python convert_to_cog.py --all --validate
if ($LASTEXITCODE -ne 0) { Write-Host "Aviso: verifique logs/convert_raster.log" -ForegroundColor Yellow }

# Passo 3: Upload para S3
Write-Host "`n[4/4] Fazendo upload para S3..." -ForegroundColor Yellow
if ($DryRun) {
    python upload_to_s3.py --all --dry-run
} else {
    python upload_to_s3.py --all --create-bucket
}

Write-Host "`n================================================" -ForegroundColor Green
Write-Host "  Pipeline concluído!" -ForegroundColor Green
Write-Host "  Verifique: aws s3 ls s3://$BucketName/bases/mt/" -ForegroundColor Green
Write-Host "================================================" -ForegroundColor Green
