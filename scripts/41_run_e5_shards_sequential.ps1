param(
    [int]$ShardCount = 16,
    [int]$PollSeconds = 30
)

$ErrorActionPreference = 'Stop'
$Python = Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$InputDir = Join-Path $Root 'outputs\runs\E4-r01-primary\phrasing_input_shards'
$OutputPath = Join-Path $Root 'outputs\runs\E5-r01-primary\embeddings_body_prose.parquet'
$WorkersDir = Join-Path $Root 'outputs\runs\E5-r01-primary\embeddings_body_prose.workers'

for ($shard = 0; $shard -lt $ShardCount; $shard++) {
    $statusPath = Join-Path $WorkersDir ("status-{0:D2}.json" -f $shard)
    while (Test-Path $statusPath) {
        $status = Get-Content $statusPath -Raw | ConvertFrom-Json
        if ($status.status -eq 'complete') { break }
        if ($status.status -eq 'running') {
            Start-Sleep -Seconds $PollSeconds
            continue
        }
        break
    }

    if (Test-Path $statusPath) {
        $status = Get-Content $statusPath -Raw | ConvertFrom-Json
        if ($status.status -eq 'complete') { continue }
    }

    & $Python (Join-Path $PSScriptRoot '40_e5_build_embeddings_gpu_resumable.py') `
        --run-id E5-r01-primary `
        --device cpu `
        --input-dir $InputDir `
        --out $OutputPath `
        --max-shards 1 `
        --batch-size 512 `
        --model-batch-size 256 `
        --torch-threads 8
    if ($LASTEXITCODE -ne 0) { throw "Shard $shard failed with exit code $LASTEXITCODE" }
}

Write-Output 'All E5 shards completed.'
