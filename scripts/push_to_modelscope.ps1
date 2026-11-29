<#
.SYNOPSIS
  Copies this repository into a ModelScope Docker Studio and pushes it.

.DESCRIPTION
  Clones the Studio's git repo into a temp folder, copies the project in (keeping the Studio's own
  README.md and .gitattributes), installs Dockerfile.modelscope as the Studio's Dockerfile, tracks large
  files with Git LFS, commits and pushes. Afterwards open the Studio -> Settings -> Launch.

  Needs Git and Git LFS (Git for Windows includes LFS). Run from anywhere:

.EXAMPLE
  .\scripts\push_to_modelscope.ps1 -Studio "your-username/agriagent-punjab" -Token "ms-xxxxxxxx"

.PARAMETER Studio
  "owner/studio-name", as in the Studio's web address.
.PARAMETER Token
  ModelScope access token (your profile -> Access Token).
.PARAMETER Domain
  www.modelscope.cn (default) or www.modelscope.ai, whichever site you created the Studio on.
#>
param(
    [Parameter(Mandatory = $true)][string]$Studio,
    [Parameter(Mandatory = $true)][string]$Token,
    [string]$Domain = "www.modelscope.cn"
)
$ErrorActionPreference = "Stop"

git lfs version *> $null
if ($LASTEXITCODE -ne 0) { throw "Git LFS is not installed. Install it from https://git-lfs.com and run this again." }

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$work = Join-Path $env:TEMP ("modelscope-" + ($Studio -replace "[/\\]", "-"))
if (Test-Path $work) { Remove-Item $work -Recurse -Force }

Write-Host "Cloning the Studio repo..." -ForegroundColor Cyan
git clone "https://oauth2:$Token@$Domain/$Studio.git" $work
if ($LASTEXITCODE -ne 0) { throw "Clone failed. Check -Studio, -Token and -Domain." }

Write-Host "Copying project files..." -ForegroundColor Cyan
# Skips build output, caches, local databases (rebuilt from db/dump at start-up), training checkpoints,
# secrets, and the Render Dockerfile. The Studio's README.md (its settings page) is kept.
robocopy $repo $work /E /NFL /NDL /NJH /NJS /NP `
    /XD .git node_modules dist __pycache__ uploads chroma_pau_store "checkpoint-*" .venv venv `
    /XF README.md Dockerfile .env "*.db" "*.bak" "*.pyc" | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copy failed (robocopy exit code $LASTEXITCODE)." }

Copy-Item (Join-Path $repo "Dockerfile.modelscope") (Join-Path $work "Dockerfile") -Force

Set-Location $work
git lfs install --local | Out-Null
# The 9 MB database dump stays a normal git file, so the site's data never depends on LFS.
git lfs track "*.safetensors" "*.pt" "*.bin" "*.pdf" "*.xlsx" "*.xls" "*.traineddata" `
    "*.png" "*.jpg" "*.jpeg" "*.webp" "tokenizer.json" | Out-Null
git add -A

$identity = @()
if (-not (git config user.email)) { $identity = @("-c", "user.name=AgriAgent deploy", "-c", "user.email=deploy@localhost") }
git @identity commit -q -m "Deploy AgriAgent Punjab (website + SmolLM3 QLoRA on CPU)"
if ($LASTEXITCODE -ne 0) { Write-Host "Nothing new to commit." -ForegroundColor Yellow }

Write-Host "Pushing (the first push uploads ~150 MB)..." -ForegroundColor Cyan
git push origin HEAD
if ($LASTEXITCODE -ne 0) { throw "Push failed." }

Set-Location $repo
Write-Host ""
Write-Host "Done. Open https://$Domain/studios/$Studio -> Settings -> Launch, then View Logs." -ForegroundColor Green
Write-Host "The temp copy is in $work (its git config holds your token; delete it when finished)."
