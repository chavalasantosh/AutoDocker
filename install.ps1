$ErrorActionPreference = "Stop"

$BaseUrl = if ($env:AUTODOCKER_BASE_URL) {
    $env:AUTODOCKER_BASE_URL.TrimEnd('/')
} else {
    "https://github.com/chavalasantosh/AutoDocker/releases/latest/download"
}

$BinName = "autodocker-windows-x86_64.exe"
$InstallDir = Join-Path $env:LOCALAPPDATA "AutoDocker\bin"
$DestPath = Join-Path $InstallDir "autodocker.exe"
$TmpDir = Join-Path $env:TEMP ("autodocker_install_" + [guid]::NewGuid().ToString("N"))

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null

try {
    $TmpBin = Join-Path $TmpDir $BinName
    $TmpSums = Join-Path $TmpDir "SHA256SUMS.txt"

    Write-Host "Downloading $BinName from $BaseUrl ..."
    Invoke-WebRequest -Uri "$BaseUrl/$BinName" -OutFile $TmpBin -UseBasicParsing

    try {
        Invoke-WebRequest -Uri "$BaseUrl/SHA256SUMS.txt" -OutFile $TmpSums -UseBasicParsing
        $ExpectedLine = Get-Content $TmpSums | Where-Object { $_ -match $BinName } | Select-Object -First 1
        if ($ExpectedLine) {
            $ExpectedHash = ($ExpectedLine -split '\s+')[0].ToLowerInvariant()
            $ActualHash = (Get-FileHash -Path $TmpBin -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($ActualHash -ne $ExpectedHash) {
                throw "SHA256 verification failed! Expected $ExpectedHash, got $ActualHash"
            }
            Write-Host "SHA256 verified ($ActualHash)."
        }
    } catch {
        if ($_.Exception.Message -like "SHA256 verification failed*") { throw }
        Write-Warning "SHA256SUMS.txt not available; skipping checksum verification."
    }

    Move-Item -Force -Path $TmpBin -Destination $DestPath

    $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $UserPath) { $UserPath = "" }
    $Parts = $UserPath -split ';' | Where-Object { $_ -ne "" }
    if ($Parts -notcontains $InstallDir) {
        [Environment]::SetEnvironmentVariable("Path", (($Parts + $InstallDir) -join ';'), "User")
    }
    if (($env:Path -split ';') -notcontains $InstallDir) {
        $env:Path = "$InstallDir;$env:Path"
    }

    Write-Host ""
    Write-Host "Installed AutoDocker to: $DestPath"
    Write-Host "Run 'autodocker .' inside any project folder."
} finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $TmpDir
}
