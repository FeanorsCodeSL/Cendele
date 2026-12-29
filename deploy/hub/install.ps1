param(
    [ValidateSet('install', 'upgrade', 'uninstall')]
    [string]$Action = 'install',
    [string]$Name = '',
    [string]$Bind = '',
    [switch]$AllowPublicBind,
    [string]$Port = '8443',
    [string]$Dir = '',
    [string]$Version = 'latest',
    [string]$Image = '',
    [string]$ComposeFile = '',
    [string]$Project = '',
    [string]$ReleaseBase = 'https://github.com/FeanorsCodeSL/Cendele/releases',
    [switch]$NoPull,
    [switch]$Purge,
    [switch]$Help
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}

if ($PSVersionTable.PSVersion.Major -lt 6) {
    if ([System.Enum]::IsDefined([System.Net.SecurityProtocolType], 'Tls12')) {
        [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor [System.Net.SecurityProtocolType]::Tls12
    }
}

$DefaultImageRepo = 'ghcr.io/feanorscodesl/cendele-hub'
$DefaultProject = 'cendele-hub'
$DefaultPort = '8443'
$MarkerName = '.cendele-hub-install'
$ManagedId = 'cendele-hub-installer'
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$ProjectExplicit = $PSBoundParameters.ContainsKey('Project') -and (-not [string]::IsNullOrEmpty($Project))
$VersionExplicit = $PSBoundParameters.ContainsKey('Version')
$PipedInput = $null
if ($MyInvocation.ExpectingInput) {
    $PipedInput = @($input)
}

function Write-Usage {
    $lines = @(
        'Usage: install.ps1 [install|upgrade|uninstall] [OPTIONS]',
        '',
        'Actions:',
        '  install               Install and initialize the Cendele Hub (default)',
        '  upgrade               Recreate an installed Hub on a new image version',
        '  uninstall             Stop and remove the Hub container (keeps /data by default)',
        '',
        'Options:',
        '  -Action ACTION        install, upgrade, or uninstall (default: install)',
        '  -Name HOST            Hub DNS name or private IPv4/IPv6 address',
        '  -Bind IP              Host IP address to bind (default: 0.0.0.0 on Windows)',
        '  -AllowPublicBind      Allow binding public IPv4/IPv6 or :: addresses',
        '  -Port PORT            Host TCP port to publish (default: 8443)',
        '  -Dir PATH             Installation directory (default: $HOME\cendele-hub)',
        '  -Version TAG|latest   Release tag or latest (default: latest)',
        '  -Image IMAGE          Explicit Hub container image reference',
        '  -ComposeFile PATH     Use a local compose.yaml instead of downloading',
        '  -Project NAME         Docker Compose project name (default: cendele-hub)',
        '  -ReleaseBase URL      Release base URL',
        '  -NoPull               Skip pulling the container image',
        '  -Purge                Remove state volume and managed files on uninstall',
        '  -Help                 Show this help message'
    )
    Write-Output ($lines -join [Environment]::NewLine)
}

function Exit-Error {
    param(
        [string]$Message,
        [int]$Code = 1
    )
    [Console]::Error.WriteLine("Error: $Message")
    exit $Code
}

function Assert-SafeValue {
    param(
        [string]$Label,
        [string]$Value
    )
    if ([string]::IsNullOrEmpty($Value)) {
        Exit-Error "$Label cannot be empty." 2
    }
    if ($Value -match '[\s"#$''`\\]' -or $Value -match '[^\x21-\x7E]') {
        Exit-Error "Invalid characters in $Label." 2
    }
}

function Assert-ValidProjectName {
    param([string]$Value)
    if ($Value -cnotmatch '^[a-z0-9][a-z0-9_-]*$') {
        Exit-Error "Invalid -Project name '$Value'. Use lowercase letters, digits, hyphens, and underscores." 2
    }
}

function Assert-ValidPort {
    param([string]$Value)
    if ($Value -notmatch '^[1-9][0-9]*$') {
        Exit-Error "Invalid -Port '$Value'. Port must be an integer between 1 and 65535." 2
    }
    $num = 0
    if (-not [int]::TryParse($Value, [ref]$num) -or $num -lt 1 -or $num -gt 65535) {
        Exit-Error "Invalid -Port '$Value'. Port must be an integer between 1 and 65535." 2
    }
}

function Assert-ValidVersion {
    param([string]$Value)
    if ($Value -eq 'latest') {
        return
    }
    if ($Value -notmatch '^[A-Za-z0-9][A-Za-z0-9._+-]*$' -or $Value.Contains('..')) {
        Exit-Error "Invalid -Version '$Value'." 2
    }
}

function Assert-ValidReleaseBase {
    param([string]$Value)
    Assert-SafeValue '-ReleaseBase' $Value
    if (-not ($Value.StartsWith('https://') -or $Value.StartsWith('http://'))) {
        Exit-Error '-ReleaseBase must start with https:// or http://.' 2
    }
}

function Normalize-DirectoryPath {
    param([string]$RawPath)
    if ([string]::IsNullOrWhiteSpace($RawPath)) {
        Exit-Error 'Installation directory cannot be empty.' 2
    }
    $trimmed = $RawPath.TrimEnd('\', '/')
    if ([string]::IsNullOrEmpty($trimmed) -or $trimmed -match '^[A-Za-z]:$') {
        Exit-Error "Refusing to use root path '$RawPath' as installation directory." 1
    }
    $full = [System.IO.Path]::GetFullPath($trimmed)
    $root = [System.IO.Path]::GetPathRoot($full).TrimEnd('\', '/')
    if ($full.TrimEnd('\', '/').Equals($root, [System.StringComparison]::OrdinalIgnoreCase)) {
        Exit-Error "Refusing to use root path '$RawPath' as installation directory." 1
    }
    return $full.TrimEnd('\', '/')
}

function Test-IsReparsePoint {
    param([string]$TargetPath)
    try {
        $attrs = [System.IO.File]::GetAttributes($TargetPath)
        return (($attrs -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
    } catch {
        return $false
    }
}

function Assert-NotReparsePoint {
    param([string]$TargetPath)
    if (Test-IsReparsePoint $TargetPath) {
        Exit-Error "Refusing symlinked or junctioned path: $TargetPath" 1
    }
}

function Assert-SafeDirAndFiles {
    param([string]$TargetDir)
    Assert-NotReparsePoint $TargetDir
    if ([System.IO.File]::Exists($TargetDir)) {
        Exit-Error "Installation path exists and is not a directory: $TargetDir" 1
    }
    foreach ($name in @('compose.yaml', '.env', 'cendele.crt', $MarkerName)) {
        $candidate = Join-Path $TargetDir $name
        Assert-NotReparsePoint $candidate
        if ([System.IO.Directory]::Exists($candidate)) {
            Exit-Error "Managed path exists and is a directory: $candidate" 1
        }
    }
}

function Unwrap-HostAddress {
    param([string]$RawValue)
    if ($RawValue.StartsWith('[') -and $RawValue.EndsWith(']') -and $RawValue.Length -gt 2) {
        $inner = $RawValue.Substring(1, $RawValue.Length - 2)
        if ($inner.Contains(':')) {
            return $inner
        }
    }
    return $RawValue
}

function Get-AddressClass {
    param([string]$RawValue)
    if ([string]::IsNullOrEmpty($RawValue)) {
        return 'invalid'
    }
    if ($RawValue.Contains(':')) {
        if ($RawValue.Contains('%') -or $RawValue -match '\s') {
            return 'invalid'
        }
        $ip6 = $null
        if (-not [System.Net.IPAddress]::TryParse($RawValue, [ref]$ip6)) {
            return 'invalid'
        }
        if ($ip6.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetworkV6) {
            return 'invalid'
        }
        $b = $ip6.GetAddressBytes()
        $allZero = $true
        $first15Zero = $true
        for ($i = 0; $i -lt 16; $i++) {
            if ($b[$i] -ne 0) {
                $allZero = $false
                if ($i -lt 15) {
                    $first15Zero = $false
                }
            }
        }
        if ($allZero) {
            return 'wildcard_v6'
        }
        if ($first15Zero -and $b[15] -eq 1) {
            return 'private_v6'
        }
        if (($b[0] -band 0xFE) -eq 0xFC) {
            return 'private_v6'
        }
        if ($b[0] -eq 0xFE -and ($b[1] -band 0xC0) -eq 0x80) {
            return 'private_v6'
        }
        return 'public_v6'
    }
    if ($RawValue -match '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$') {
        $parts = $RawValue.Split('.')
        if ($parts.Length -ne 4) {
            return 'invalid'
        }
        $octets = New-Object int[] 4
        for ($i = 0; $i -lt 4; $i++) {
            if ($parts[$i].Length -lt 1 -or $parts[$i].Length -gt 3 -or $parts[$i] -match '^0[0-9]') {
                return 'invalid'
            }
            $val = 0
            if (-not [int]::TryParse($parts[$i], [ref]$val) -or $val -lt 0 -or $val -gt 255) {
                return 'invalid'
            }
            $octets[$i] = $val
        }
        if ($octets[0] -eq 0 -and $octets[1] -eq 0 -and $octets[2] -eq 0 -and $octets[3] -eq 0) {
            return 'wildcard_v4'
        }
        if ($octets[0] -eq 10) {
            return 'private_v4'
        }
        if ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) {
            return 'private_v4'
        }
        if ($octets[0] -eq 192 -and $octets[1] -eq 168) {
            return 'private_v4'
        }
        if ($octets[0] -eq 127) {
            return 'private_v4'
        }
        if ($octets[0] -eq 100 -and $octets[1] -ge 64 -and $octets[1] -le 127) {
            return 'private_v4'
        }
        if ($octets[0] -eq 169 -and $octets[1] -eq 254) {
            return 'private_v4'
        }
        return 'public_v4'
    }
    if ($RawValue.Length -ge 1 -and $RawValue.Length -le 253 -and (-not $RawValue.StartsWith('.')) -and (-not $RawValue.EndsWith('.'))) {
        $labels = $RawValue.Split('.')
        $hasAlpha = $false
        $valid = $true
        foreach ($label in $labels) {
            if ($label.Length -lt 1 -or $label.Length -gt 63) {
                $valid = $false
                break
            }
            if ($label -notmatch '^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?$') {
                $valid = $false
                break
            }
            if ($label -match '[A-Za-z]') {
                $hasAlpha = $true
            }
        }
        if ($valid -and $hasAlpha) {
            return 'dns'
        }
    }
    return 'invalid'
}

function Format-HubUrl {
    param(
        [string]$HostValue,
        [string]$PortValue
    )
    if ($HostValue.Contains(':')) {
        return "https://[$HostValue]:$PortValue/"
    }
    return "https://${HostValue}:${PortValue}/"
}

function Format-NativeArgument {
    param([string]$Arg)
    if ($null -eq $Arg -or $Arg.Length -eq 0) {
        return '""'
    }
    if ($Arg -notmatch '[\s"]') {
        return $Arg
    }
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('"')
    $backslashes = 0
    for ($i = 0; $i -lt $Arg.Length; $i++) {
        $ch = $Arg[$i]
        if ($ch -eq '\') {
            $backslashes++
        } elseif ($ch -eq '"') {
            [void]$sb.Append('\', $backslashes * 2 + 1)
            [void]$sb.Append('"')
            $backslashes = 0
        } else {
            if ($backslashes -gt 0) {
                [void]$sb.Append('\', $backslashes)
                $backslashes = 0
            }
            [void]$sb.Append($ch)
        }
    }
    if ($backslashes -gt 0) {
        [void]$sb.Append('\', $backslashes * 2)
    }
    [void]$sb.Append('"')
    return $sb.ToString()
}

function Get-DockerExecutable {
    $cmd = Get-Command docker -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $cmd) {
        Exit-Error "Docker CLI ('docker') is not installed or not in PATH." 1
    }
    return $cmd.Source
}

function Invoke-DockerCapture {
    param(
        [string]$DockerExe,
        [string[]]$Arguments,
        [hashtable]$EnvOverrides = @{}
    )
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $DockerExe
    $quoted = @()
    foreach ($a in $Arguments) {
        $quoted += (Format-NativeArgument $a)
    }
    $psi.Arguments = ($quoted -join ' ')
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    foreach ($key in $EnvOverrides.Keys) {
        $psi.EnvironmentVariables[$key] = [string]$EnvOverrides[$key]
    }
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    [void]$proc.Start()
    $stderrTask = $proc.StandardError.ReadToEndAsync()
    $ms = New-Object System.IO.MemoryStream
    try {
        $proc.StandardOutput.BaseStream.CopyTo($ms)
        $proc.WaitForExit()
        $stderrText = $stderrTask.GetAwaiter().GetResult()
        $stdoutBytes = $ms.ToArray()
        $stdoutText = $Utf8NoBom.GetString($stdoutBytes)
        return [PSCustomObject]@{
            ExitCode = $proc.ExitCode
            StdoutBytes = $stdoutBytes
            StdoutText = $stdoutText
            StderrText = $stderrText
        }
    } finally {
        $ms.Dispose()
        $proc.Dispose()
    }
}

function Invoke-DockerPassthrough {
    param(
        [string]$DockerExe,
        [string[]]$Arguments,
        [hashtable]$EnvOverrides = @{},
        [object[]]$InputLines = $null,
        [string]$FailureMessage = 'Docker command failed.'
    )
    $saved = @{}
    foreach ($key in $EnvOverrides.Keys) {
        $exists = Test-Path -LiteralPath "Env:$key"
        $prev = $null
        if ($exists) {
            $prev = (Get-Item -LiteralPath "Env:$key").Value
        }
        $saved[$key] = [PSCustomObject]@{ Exists = $exists; Value = $prev }
        Set-Item -LiteralPath "Env:$key" -Value ([string]$EnvOverrides[$key])
    }
    $exitCode = 0
    try {
        if ($null -ne $InputLines) {
            $InputLines | & $DockerExe @Arguments
        } else {
            & $DockerExe @Arguments
        }
        $exitCode = $LASTEXITCODE
    } finally {
        foreach ($key in $saved.Keys) {
            $entry = $saved[$key]
            if ($entry.Exists) {
                Set-Item -LiteralPath "Env:$key" -Value $entry.Value
            } else {
                Remove-Item -LiteralPath "Env:$key" -ErrorAction SilentlyContinue
            }
        }
    }
    if ($exitCode -ne 0) {
        Exit-Error $FailureMessage 1
    }
}

function Assert-DockerComposeAvailable {
    param([string]$DockerExe)
    $res = Invoke-DockerCapture -DockerExe $DockerExe -Arguments @('compose', 'version')
    if ($res.ExitCode -ne 0) {
        Exit-Error "Docker Compose v2 ('docker compose') is not available." 1
    }
}

function Get-Sha256HexBytes {
    param([byte[]]$Data)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $digest = $sha.ComputeHash($Data)
        return ([System.BitConverter]::ToString($digest).Replace('-', '').ToLowerInvariant())
    } finally {
        $sha.Dispose()
    }
}

function Get-CertDerSha256 {
    param([string]$CertPath)
    try {
        $raw = [System.IO.File]::ReadAllBytes($CertPath)
        $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList (, $raw)
        try {
            $hex = Get-Sha256HexBytes $cert.RawData
            if ($hex -notmatch '^[0-9a-f]{64}$') {
                Exit-Error "Failed to compute DER SHA-256 fingerprint for $CertPath." 1
            }
            return $hex
        } finally {
            $cert.Dispose()
        }
    } catch {
        Exit-Error "Failed to compute DER SHA-256 fingerprint for ${CertPath}: $($_.Exception.Message)" 1
    }
}

function Get-EffectiveUrl {
    param([string]$Url)
    try {
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -MaximumRedirection 5 -ErrorAction Stop
        if ($null -ne $resp.BaseResponse) {
            if ($resp.BaseResponse.PSObject.Properties['ResponseUri'] -and $null -ne $resp.BaseResponse.ResponseUri) {
                return $resp.BaseResponse.ResponseUri.AbsoluteUri
            }
            if ($resp.BaseResponse.PSObject.Properties['RequestMessage'] -and $null -ne $resp.BaseResponse.RequestMessage -and $null -ne $resp.BaseResponse.RequestMessage.RequestUri) {
                return $resp.BaseResponse.RequestMessage.RequestUri.AbsoluteUri
            }
        }
    } catch {
        return ''
    }
    return ''
}

function Get-SingleRedirectLocation {
    param([string]$Url)
    try {
        $req = [System.Net.HttpWebRequest]::Create($Url)
        $req.Method = 'GET'
        $req.AllowAutoRedirect = $false
        $resp = $null
        try {
            $resp = $req.GetResponse()
        } catch [System.Net.WebException] {
            $resp = $_.Exception.Response
        }
        if ($null -ne $resp) {
            try {
                $loc = $resp.Headers['Location']
                if ($null -ne $loc) {
                    return [string]$loc
                }
            } finally {
                $resp.Dispose()
            }
        }
    } catch {
        return ''
    }
    return ''
}

function Resolve-ReleaseDownloadBase {
    param(
        [string]$BaseUrl,
        [string]$TargetVersion
    )
    $cleanBase = $BaseUrl.TrimEnd('/')
    if ($TargetVersion -ne 'latest') {
        return [PSCustomObject]@{
            DownloadBase = "$cleanBase/download/$TargetVersion"
            ResolvedTag = $TargetVersion
        }
    }
    $finalUrl = Get-EffectiveUrl "$cleanBase/latest"
    if (-not [string]::IsNullOrEmpty($finalUrl)) {
        $finalUrl = ($finalUrl -split '[?#]', 2)[0].TrimEnd('/')
        if ($finalUrl -match '^(.*)/tag/([^/]+)$') {
            return [PSCustomObject]@{
                DownloadBase = "$($Matches[1])/download/$($Matches[2])"
                ResolvedTag = $Matches[2]
            }
        }
        if ($finalUrl -match '^(.*)/download/([^/]+)$') {
            return [PSCustomObject]@{
                DownloadBase = "$($Matches[1])/download/$($Matches[2])"
                ResolvedTag = $Matches[2]
            }
        }
    }
    $loc = Get-SingleRedirectLocation "$cleanBase/latest/download/SHA256SUMS"
    if (-not [string]::IsNullOrEmpty($loc)) {
        $loc = ($loc -split '[?#]', 2)[0]
        if ($loc -match '^(.*)/download/([^/]+)/SHA256SUMS$') {
            $prefix = $Matches[1]
            $tag = $Matches[2]
            if ($prefix.StartsWith('/')) {
                $uri = New-Object System.Uri($cleanBase)
                $prefix = $uri.GetLeftPart([System.UriPartial]::Authority) + $prefix
            }
            return [PSCustomObject]@{
                DownloadBase = "$prefix/download/$tag"
                ResolvedTag = $tag
            }
        }
    }
    Exit-Error "Unable to resolve a concrete release tag for -Version latest from ${cleanBase}; pass an explicit -Version vX.Y.Z." 1
}

function Invoke-HttpDownloadFile {
    param(
        [string]$Url,
        [string]$OutPath
    )
    try {
        Invoke-WebRequest -Uri $Url -OutFile $OutPath -UseBasicParsing -MaximumRedirection 5 -ErrorAction Stop
    } catch {
        Exit-Error "Failed to download ${Url}: $($_.Exception.Message)" 1
    }
}

function Assert-ComposeChecksum {
    param(
        [string]$SumsPath,
        [string]$ComposePath
    )
    $lines = [System.IO.File]::ReadAllLines($SumsPath)
    $expected = $null
    foreach ($rawLine in $lines) {
        $line = $rawLine.TrimEnd("`r")
        if ($line -match '^([0-9A-Fa-f]{64})[ \t]+\*?(\./)?compose\.yaml$') {
            $hash = $Matches[1].ToLowerInvariant()
            if ($null -ne $expected -and $expected -ne $hash) {
                Exit-Error 'SHA256SUMS contains conflicting entries for compose.yaml.' 1
            }
            $expected = $hash
        }
    }
    if ($null -eq $expected) {
        Exit-Error 'SHA256SUMS does not contain a checksum entry for compose.yaml.' 1
    }
    $actual = Get-Sha256HexBytes ([System.IO.File]::ReadAllBytes($ComposePath))
    if ($actual -ne $expected) {
        Exit-Error "SHA-256 verification failed for compose.yaml (expected $expected, got $actual)." 1
    }
}

function Get-ComposeDefaultImage {
    param([string]$ComposePath)
    foreach ($rawLine in [System.IO.File]::ReadAllLines($ComposePath)) {
        $line = $rawLine.TrimEnd("`r")
        if ($line -match '\$\{CENDELE_IMAGE:-([^}]+)\}') {
            return $Matches[1]
        }
    }
    return ''
}

function Read-KvFile {
    param([string]$Path)
    $map = @{}
    foreach ($rawLine in [System.IO.File]::ReadAllLines($Path)) {
        $line = $rawLine.TrimEnd("`r")
        $eq = $line.IndexOf('=')
        if ($eq -gt 0) {
            $k = $line.Substring(0, $eq)
            $v = $line.Substring($eq + 1)
            $map[$k] = $v
        }
    }
    return $map
}

function Write-BytesAtomic {
    param(
        [string]$DestPath,
        [byte[]]$Content
    )
    Assert-NotReparsePoint $DestPath
    $parent = [System.IO.Path]::GetDirectoryName($DestPath)
    $tmp = Join-Path $parent ('.cendele-tmp-' + [System.Guid]::NewGuid().ToString('N'))
    try {
        [System.IO.File]::WriteAllBytes($tmp, $Content)
        if ([System.IO.File]::Exists($DestPath)) {
            [System.IO.File]::Replace($tmp, $DestPath, [System.Management.Automation.Language.NullString]::Value)
        } else {
            [System.IO.File]::Move($tmp, $DestPath)
        }
    } finally {
        if ([System.IO.File]::Exists($tmp)) {
            [System.IO.File]::Delete($tmp)
        }
    }
}

function Write-EnvFile {
    param(
        [string]$DestPath,
        [string]$ImageValue,
        [string]$BindValue,
        [string]$PortValue,
        [string]$NameValue,
        [string]$ProjectValue
    )
    $text = "COMPOSE_PROJECT_NAME=$ProjectValue`nCENDELE_IMAGE=$ImageValue`nCENDELE_BIND=$BindValue`nCENDELE_PORT=$PortValue`nCENDELE_NAME=$NameValue`n"
    Write-BytesAtomic -DestPath $DestPath -Content ($Utf8NoBom.GetBytes($text))
}

function Write-MarkerFile {
    param(
        [string]$DestPath,
        [string]$ProjectValue
    )
    $text = "MANAGED_BY=$ManagedId`nPROJECT=$ProjectValue`nVOLUME=${ProjectValue}_state`n"
    Write-BytesAtomic -DestPath $DestPath -Content ($Utf8NoBom.GetBytes($text))
}

function Read-AndVerifyMarker {
    param(
        [string]$InstallDir,
        [bool]$IsProjectExplicit,
        [string]$RequestedProject
    )
    $markerPath = Join-Path $InstallDir $MarkerName
    Assert-NotReparsePoint $markerPath
    if (-not [System.IO.File]::Exists($markerPath)) {
        Exit-Error "Refusing to operate on unmanaged directory '$InstallDir' (missing $MarkerName)." 1
    }
    $kv = Read-KvFile $markerPath
    $managedBy = if ($kv.ContainsKey('MANAGED_BY')) { $kv['MANAGED_BY'] } else { '' }
    $markerProject = if ($kv.ContainsKey('PROJECT')) { $kv['PROJECT'] } else { '' }
    $markerVolume = if ($kv.ContainsKey('VOLUME')) { $kv['VOLUME'] } else { '' }
    if ($managedBy -ne $ManagedId) {
        Exit-Error "Invalid installation marker in '$markerPath' (unexpected MANAGED_BY)." 1
    }
    if ($markerProject -cnotmatch '^[a-z0-9][a-z0-9_-]*$') {
        Exit-Error "Invalid installation marker in '$markerPath' (invalid PROJECT)." 1
    }
    if ($markerVolume -ne "${markerProject}_state") {
        Exit-Error "Invalid installation marker in '$markerPath' (VOLUME does not match PROJECT)." 1
    }
    if ($IsProjectExplicit -and $RequestedProject -ne $markerProject) {
        Exit-Error "Requested -Project '$RequestedProject' does not match installed project '$markerProject' in '$InstallDir'." 1
    }
    return [PSCustomObject]@{
        Project = $markerProject
        Volume = $markerVolume
    }
}

function Assert-VolumeOwnership {
    param(
        [string]$DockerExe,
        [string]$VolumeName,
        [string]$ExpectedProject
    )
    $volInspect = Invoke-DockerCapture -DockerExe $DockerExe -Arguments @('volume', 'inspect', '-f', '{{json .Labels}}', $VolumeName)
    if ($volInspect.ExitCode -ne 0) {
        $errText = $volInspect.StderrText.Trim()
        if ($errText -match '(?i)no such volume|not found') {
            return $false
        }
        Exit-Error "Failed to inspect Docker volume '${VolumeName}': $errText" 1
    }
    $rawJson = $volInspect.StdoutText.Trim()
    $volProject = ''
    $volLogical = ''
    if (-not [string]::IsNullOrEmpty($rawJson) -and $rawJson -ne 'null') {
        try {
            $labels = $rawJson | ConvertFrom-Json
            if ($null -ne $labels -and $labels.PSObject.Properties['com.docker.compose.project']) {
                $volProject = [string]$labels.'com.docker.compose.project'
            }
            if ($null -ne $labels -and $labels.PSObject.Properties['com.docker.compose.volume']) {
                $volLogical = [string]$labels.'com.docker.compose.volume'
            }
        } catch {
            $volProject = ''
            $volLogical = ''
        }
    }
    if ($volProject -ne $ExpectedProject -or ((-not [string]::IsNullOrEmpty($volLogical)) -and $volLogical -ne 'state')) {
        Exit-Error "Refusing to operate on foreign Docker volume '$VolumeName' (project label: '$volProject', volume label: '$volLogical', expected: '$ExpectedProject'/'state')." 1
    }
    return $true
}

function Build-ComposeArgs {
    param(
        [string]$ProjectName,
        [string]$EnvPath,
        [string]$ComposePath,
        [string[]]$TailArgs
    )
    $list = @('compose', '-p', $ProjectName, '--env-file', $EnvPath, '-f', $ComposePath)
    return ($list + $TailArgs)
}

if ($Help) {
    Write-Usage
    exit 0
}

if ([string]::IsNullOrEmpty($Dir)) {
    if ([string]::IsNullOrEmpty($HOME)) {
        Exit-Error 'HOME is unset and -Dir was not provided.' 2
    }
    $Dir = Join-Path $HOME 'cendele-hub'
}
$InstallDir = Normalize-DirectoryPath $Dir

if (-not $ProjectExplicit) {
    $Project = $DefaultProject
}

$WorkTmp = Join-Path ([System.IO.Path]::GetTempPath()) ('cendele-hub-install-' + [System.Guid]::NewGuid().ToString('N'))

try {
    if ($Action -eq 'install') {
        if ([string]::IsNullOrEmpty($Name)) {
            if ((-not [Console]::IsInputRedirected) -and ($null -eq $PipedInput)) {
                $Name = Read-Host 'Hub host name or IP address (-Name)'
            }
        }
        if ([string]::IsNullOrEmpty($Name)) {
            Exit-Error '-Name HOST is required.' 2
        }
        Assert-SafeValue '-Name' $Name
        $HostName = Unwrap-HostAddress $Name
        $nameClass = Get-AddressClass $HostName
        if ($nameClass -eq 'wildcard_v4' -or $nameClass -eq 'wildcard_v6') {
            Exit-Error "-Name cannot be a wildcard address ('$HostName')." 2
        }
        if ($nameClass -eq 'invalid') {
            Exit-Error "Invalid -Name '$HostName'. Expected a DNS name, IPv4, or IPv6 address." 2
        }

        if ([string]::IsNullOrEmpty($Bind)) {
            $Bind = '0.0.0.0'
        }
        Assert-SafeValue '-Bind' $Bind
        $BindIp = Unwrap-HostAddress $Bind
        $bindClass = Get-AddressClass $BindIp
        if ($bindClass -eq 'private_v4' -or $bindClass -eq 'private_v6' -or $bindClass -eq 'wildcard_v4') {
        } elseif ($bindClass -eq 'wildcard_v6' -or $bindClass -eq 'public_v4' -or $bindClass -eq 'public_v6') {
            if (-not $AllowPublicBind) {
                Exit-Error "Refusing public or IPv6 wildcard bind address '$BindIp' without -AllowPublicBind." 2
            }
        } else {
            Exit-Error "Invalid -Bind '$BindIp'. Expected an IPv4 or IPv6 address." 2
        }

        Assert-ValidPort $Port
        Assert-ValidProjectName $Project
        Assert-ValidVersion $Version
        Assert-ValidReleaseBase $ReleaseBase
        if (-not [string]::IsNullOrEmpty($Image)) {
            Assert-SafeValue '-Image' $Image
        }

        $dockerExe = Get-DockerExecutable
        Assert-DockerComposeAvailable $dockerExe
        Assert-SafeDirAndFiles $InstallDir

        $existingMarker = Join-Path $InstallDir $MarkerName
        if ([System.IO.File]::Exists($existingMarker)) {
            $verified = Read-AndVerifyMarker -InstallDir $InstallDir -IsProjectExplicit $ProjectExplicit -RequestedProject $Project
            $Project = $verified.Project
        } else {
            foreach ($conflictName in @('compose.yaml', '.env', 'cendele.crt')) {
                $conflictPath = Join-Path $InstallDir $conflictName
                if ([System.IO.File]::Exists($conflictPath) -or [System.IO.Directory]::Exists($conflictPath)) {
                    Exit-Error "Refusing to overwrite existing unmanaged file '$conflictPath' in unmarked directory '$InstallDir'." 1
                }
            }
        }

        [void][System.IO.Directory]::CreateDirectory($WorkTmp)
        $stagedCompose = Join-Path $WorkTmp 'compose.yaml'
        $resolvedTag = ''
        if (-not [string]::IsNullOrEmpty($ComposeFile)) {
            Assert-NotReparsePoint $ComposeFile
            if (-not [System.IO.File]::Exists($ComposeFile)) {
                Exit-Error "Compose file not found: $ComposeFile" 1
            }
            [System.IO.File]::Copy($ComposeFile, $stagedCompose, $true)
        } else {
            $resolved = Resolve-ReleaseDownloadBase -BaseUrl $ReleaseBase -TargetVersion $Version
            $resolvedTag = $resolved.ResolvedTag
            $stagedSums = Join-Path $WorkTmp 'SHA256SUMS'
            Invoke-HttpDownloadFile -Url "$($resolved.DownloadBase)/SHA256SUMS" -OutPath $stagedSums
            Invoke-HttpDownloadFile -Url "$($resolved.DownloadBase)/compose.yaml" -OutPath $stagedCompose
            Assert-ComposeChecksum -SumsPath $stagedSums -ComposePath $stagedCompose
        }

        if (-not [string]::IsNullOrEmpty($Image)) {
            $targetImage = $Image
        } elseif ($Version -ne 'latest') {
            $targetImage = "${DefaultImageRepo}:${Version}"
        } elseif (-not [string]::IsNullOrEmpty($resolvedTag)) {
            $targetImage = "${DefaultImageRepo}:${resolvedTag}"
        } else {
            $defaultFromCompose = Get-ComposeDefaultImage $stagedCompose
            if (-not [string]::IsNullOrEmpty($defaultFromCompose)) {
                $targetImage = $defaultFromCompose
            } else {
                $targetImage = "${DefaultImageRepo}:latest"
            }
        }
        Assert-SafeValue 'image' $targetImage

        $stageEnvPath = Join-Path $WorkTmp 'stage.env'
        Write-EnvFile -DestPath $stageEnvPath -ImageValue $targetImage -BindValue $BindIp -PortValue $Port -NameValue $HostName -ProjectValue $Project
        $envOverrides = @{
            COMPOSE_PROJECT_NAME = $Project
            CENDELE_IMAGE = $targetImage
            CENDELE_BIND = $BindIp
            CENDELE_PORT = $Port
        }

        if (-not $NoPull) {
            $pullArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $stageEnvPath -ComposePath $stagedCompose -TailArgs @('pull', 'hub')
            Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $pullArgs -EnvOverrides $envOverrides -FailureMessage "Failed to pull Hub image '$targetImage'."
        }
        $imgCheck = Invoke-DockerCapture -DockerExe $dockerExe -Arguments @('image', 'inspect', '-f', '{{.Id}}', $targetImage)
        if ($imgCheck.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($imgCheck.StdoutText)) {
            Exit-Error "Hub image '$targetImage' is not available locally." 1
        }

        $volumeName = "${Project}_state"
        [void](Assert-VolumeOwnership -DockerExe $dockerExe -VolumeName $volumeName -ExpectedProject $Project)

        $probeArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $stageEnvPath -ComposePath $stagedCompose -TailArgs @(
            'run', '--rm', '-T', '--no-deps', '--entrypoint', '/bin/sh', 'hub', '-c',
            'if [ -f /data/issuer.crt ]; then printf INITIALIZED; else printf EMPTY; fi'
        )
        $probeRes = Invoke-DockerCapture -DockerExe $dockerExe -Arguments $probeArgs -EnvOverrides $envOverrides
        if ($probeRes.ExitCode -ne 0) {
            Exit-Error "Unable to inspect Hub /data volume state: $($probeRes.StderrText.Trim())" 1
        }
        $probeOut = $probeRes.StdoutText.Trim()
        if ($probeOut -eq 'INITIALIZED') {
            Exit-Error "Hub volume '$volumeName' is already initialized (/data/issuer.crt exists). Run 'upgrade' instead." 1
        }
        if ($probeOut -ne 'EMPTY') {
            Exit-Error 'Unable to verify Hub /data volume initialization state.' 1
        }

        if (-not [System.IO.Directory]::Exists($InstallDir)) {
            [void][System.IO.Directory]::CreateDirectory($InstallDir)
        }
        Assert-SafeDirAndFiles $InstallDir

        $destCompose = Join-Path $InstallDir 'compose.yaml'
        $destEnv = Join-Path $InstallDir '.env'
        $destMarker = Join-Path $InstallDir $MarkerName
        $destCert = Join-Path $InstallDir 'cendele.crt'

        Write-BytesAtomic -DestPath $destCompose -Content ([System.IO.File]::ReadAllBytes($stagedCompose))
        Write-EnvFile -DestPath $destEnv -ImageValue $targetImage -BindValue $BindIp -PortValue $Port -NameValue $HostName -ProjectValue $Project
        Write-MarkerFile -DestPath $destMarker -ProjectValue $Project

        $nonInteractive = [Console]::IsInputRedirected -or ($null -ne $PipedInput)
        if ($nonInteractive) {
            $initTail = @('run', '--rm', '-i', '-T', 'hub', 'hub', 'init', '--name', $HostName)
        } else {
            $initTail = @('run', '--rm', '-i', 'hub', 'hub', 'init', '--name', $HostName)
        }
        $initArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs $initTail
        Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $initArgs -EnvOverrides $envOverrides -InputLines $PipedInput -FailureMessage 'Hub initialization failed.'

        $exportArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @(
            'run', '--rm', '-T', '--no-deps', '--entrypoint', 'cat', 'hub', '/data/issuer.crt'
        )
        $exportRes = Invoke-DockerCapture -DockerExe $dockerExe -Arguments $exportArgs -EnvOverrides $envOverrides
        if ($exportRes.ExitCode -ne 0 -or $exportRes.StdoutBytes.Length -eq 0) {
            Exit-Error 'Failed to export /data/issuer.crt from Hub volume.' 1
        }
        if (($exportRes.StdoutText -notmatch '-----BEGIN CERTIFICATE-----') -or ($exportRes.StdoutText -notmatch '-----END CERTIFICATE-----')) {
            Exit-Error 'Exported /data/issuer.crt is missing PEM certificate markers.' 1
        }
        Write-BytesAtomic -DestPath $destCert -Content $exportRes.StdoutBytes

        $fingerprint = Get-CertDerSha256 $destCert

        $upArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @('up', '-d', 'hub')
        Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $upArgs -EnvOverrides $envOverrides -FailureMessage 'Failed to start Hub container.'

        $url = Format-HubUrl -HostValue $HostName -PortValue $Port
        Write-Output 'Cendele Hub installed and started.'
        Write-Output "URL: $url"
        Write-Output "Bind: ${BindIp}:${Port}"
        Write-Output "Certificate: $destCert"
        Write-Output "Issuer SHA-256: $fingerprint"
        Write-Output "Project: $Project"
        Write-Output "Directory: $InstallDir"
    } elseif ($Action -eq 'upgrade') {
        Assert-ValidVersion $Version
        if ($ProjectExplicit) {
            Assert-ValidProjectName $Project
        }
        if (-not [string]::IsNullOrEmpty($Image)) {
            Assert-SafeValue '-Image' $Image
        }

        $dockerExe = Get-DockerExecutable
        Assert-DockerComposeAvailable $dockerExe
        Assert-SafeDirAndFiles $InstallDir
        if (-not [System.IO.Directory]::Exists($InstallDir)) {
            Exit-Error "Installation directory does not exist: $InstallDir" 1
        }

        $verified = Read-AndVerifyMarker -InstallDir $InstallDir -IsProjectExplicit $ProjectExplicit -RequestedProject $Project
        $Project = $verified.Project

        $destCompose = Join-Path $InstallDir 'compose.yaml'
        $destEnv = Join-Path $InstallDir '.env'
        if (-not [System.IO.File]::Exists($destCompose)) {
            Exit-Error "Missing compose.yaml in '$InstallDir'." 1
        }
        if (-not [System.IO.File]::Exists($destEnv)) {
            Exit-Error "Missing .env in '$InstallDir'." 1
        }

        $envMap = Read-KvFile $destEnv
        $savedBind = if ($envMap.ContainsKey('CENDELE_BIND')) { $envMap['CENDELE_BIND'] } else { '' }
        $savedPort = if ($envMap.ContainsKey('CENDELE_PORT')) { $envMap['CENDELE_PORT'] } else { '' }
        $savedName = if ($envMap.ContainsKey('CENDELE_NAME')) { $envMap['CENDELE_NAME'] } else { '' }
        if ([string]::IsNullOrEmpty($savedBind) -or [string]::IsNullOrEmpty($savedPort) -or [string]::IsNullOrEmpty($savedName)) {
            Exit-Error "Incomplete .env in '$InstallDir' (expected CENDELE_BIND, CENDELE_PORT, and CENDELE_NAME)." 1
        }
        Assert-ValidPort $savedPort

        if (-not [string]::IsNullOrEmpty($Image)) {
            $targetImage = $Image
        } elseif ($VersionExplicit) {
            $targetImage = "${DefaultImageRepo}:${Version}"
        } else {
            $targetImage = "${DefaultImageRepo}:latest"
        }
        Assert-SafeValue 'image' $targetImage

        if (-not [string]::IsNullOrEmpty($ComposeFile)) {
            Assert-NotReparsePoint $ComposeFile
            if (-not [System.IO.File]::Exists($ComposeFile)) {
                Exit-Error "Compose file not found: $ComposeFile" 1
            }
            Write-BytesAtomic -DestPath $destCompose -Content ([System.IO.File]::ReadAllBytes($ComposeFile))
        }

        $envOverrides = @{
            COMPOSE_PROJECT_NAME = $Project
            CENDELE_IMAGE = $targetImage
            CENDELE_BIND = $savedBind
            CENDELE_PORT = $savedPort
        }

        if (-not $NoPull) {
            $pullArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @('pull', 'hub')
            Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $pullArgs -EnvOverrides $envOverrides -FailureMessage "Failed to pull Hub image '$targetImage'."
        }
        $imgInspect = Invoke-DockerCapture -DockerExe $dockerExe -Arguments @('image', 'inspect', '-f', '{{.Id}}', $targetImage)
        $targetImageId = $imgInspect.StdoutText.Trim()
        if ($imgInspect.ExitCode -ne 0 -or [string]::IsNullOrEmpty($targetImageId)) {
            Exit-Error "Target Hub image '$targetImage' is not available locally." 1
        }

        Write-EnvFile -DestPath $destEnv -ImageValue $targetImage -BindValue $savedBind -PortValue $savedPort -NameValue $savedName -ProjectValue $Project

        $upArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @('up', '-d', '--force-recreate', '--remove-orphans', 'hub')
        Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $upArgs -EnvOverrides $envOverrides -FailureMessage 'Failed to recreate Hub container during upgrade.'

        $psArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @('ps', '-q', 'hub')
        $psRes = Invoke-DockerCapture -DockerExe $dockerExe -Arguments $psArgs -EnvOverrides $envOverrides
        $containerId = ''
        if ($psRes.ExitCode -eq 0) {
            foreach ($line in ($psRes.StdoutText -split "`r?`n")) {
                $t = $line.Trim()
                if (-not [string]::IsNullOrEmpty($t)) {
                    $containerId = $t
                    break
                }
            }
        }
        if ([string]::IsNullOrEmpty($containerId)) {
            Exit-Error 'Hub container is not present after upgrade.' 1
        }

        $containerInspect = Invoke-DockerCapture -DockerExe $dockerExe -Arguments @('inspect', '-f', '{{.Image}}', $containerId)
        $runningImageId = $containerInspect.StdoutText.Trim()
        if ($containerInspect.ExitCode -ne 0 -or [string]::IsNullOrEmpty($runningImageId) -or $runningImageId -ne $targetImageId) {
            Exit-Error "Upgraded Hub container image ID ('$runningImageId') does not match target image ID ('$targetImageId')." 1
        }

        $url = Format-HubUrl -HostValue $savedName -PortValue $savedPort
        Write-Output 'Cendele Hub upgraded.'
        Write-Output "Image: $targetImage"
        Write-Output "Image ID: $runningImageId"
        Write-Output "URL: $url"
        Write-Output "Project: $Project"
    } elseif ($Action -eq 'uninstall') {
        if ($ProjectExplicit) {
            Assert-ValidProjectName $Project
        }

        $dockerExe = Get-DockerExecutable
        Assert-DockerComposeAvailable $dockerExe
        Assert-SafeDirAndFiles $InstallDir
        if (-not [System.IO.Directory]::Exists($InstallDir)) {
            Exit-Error "Installation directory does not exist: $InstallDir" 1
        }

        $verified = Read-AndVerifyMarker -InstallDir $InstallDir -IsProjectExplicit $ProjectExplicit -RequestedProject $Project
        $Project = $verified.Project
        $markerVolume = $verified.Volume

        $destCompose = Join-Path $InstallDir 'compose.yaml'
        $destEnv = Join-Path $InstallDir '.env'
        if (-not [System.IO.File]::Exists($destCompose)) {
            Exit-Error "Missing compose.yaml in '$InstallDir'." 1
        }
        if (-not [System.IO.File]::Exists($destEnv)) {
            Exit-Error "Missing .env in '$InstallDir'." 1
        }

        $envMap = Read-KvFile $destEnv
        $savedImage = if ($envMap.ContainsKey('CENDELE_IMAGE') -and -not [string]::IsNullOrEmpty($envMap['CENDELE_IMAGE'])) { $envMap['CENDELE_IMAGE'] } else { "${DefaultImageRepo}:latest" }
        $savedBind = if ($envMap.ContainsKey('CENDELE_BIND') -and -not [string]::IsNullOrEmpty($envMap['CENDELE_BIND'])) { $envMap['CENDELE_BIND'] } else { '127.0.0.1' }
        $savedPort = if ($envMap.ContainsKey('CENDELE_PORT') -and -not [string]::IsNullOrEmpty($envMap['CENDELE_PORT'])) { $envMap['CENDELE_PORT'] } else { $DefaultPort }
        $envOverrides = @{
            COMPOSE_PROJECT_NAME = $Project
            CENDELE_IMAGE = $savedImage
            CENDELE_BIND = $savedBind
            CENDELE_PORT = $savedPort
        }

        if (-not $Purge) {
            $downArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @('down')
            Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $downArgs -EnvOverrides $envOverrides -FailureMessage 'Failed to stop Hub container.'
            Write-Output "Cendele Hub stopped. State volume $markerVolume and directory $InstallDir preserved."
        } else {
            if ($markerVolume -ne "${Project}_state") {
                Exit-Error "Recorded volume '$markerVolume' does not match project volume '${Project}_state'." 1
            }
            $volumeExists = Assert-VolumeOwnership -DockerExe $dockerExe -VolumeName $markerVolume -ExpectedProject $Project

            $downArgs = Build-ComposeArgs -ProjectName $Project -EnvPath $destEnv -ComposePath $destCompose -TailArgs @('down')
            Invoke-DockerPassthrough -DockerExe $dockerExe -Arguments $downArgs -EnvOverrides $envOverrides -FailureMessage 'Failed to stop Hub container during purge.'

            if ($volumeExists) {
                $rmRes = Invoke-DockerCapture -DockerExe $dockerExe -Arguments @('volume', 'rm', $markerVolume)
                if ($rmRes.ExitCode -ne 0) {
                    Exit-Error "Failed to remove Hub state volume '$markerVolume': $($rmRes.StderrText.Trim())" 1
                }
            }

            foreach ($managedName in @('compose.yaml', '.env', 'cendele.crt', $MarkerName)) {
                $managedPath = Join-Path $InstallDir $managedName
                Assert-NotReparsePoint $managedPath
                if ([System.IO.File]::Exists($managedPath)) {
                    [System.IO.File]::Delete($managedPath)
                }
            }

            if ([System.IO.Directory]::GetFileSystemEntries($InstallDir).Length -eq 0) {
                [System.IO.Directory]::Delete($InstallDir, $false)
                Write-Output "Cendele Hub purged and empty directory $InstallDir removed."
            } else {
                Write-Output "Cendele Hub purged. Non-empty directory $InstallDir preserved."
            }
        }
    }
} finally {
    if ([System.IO.Directory]::Exists($WorkTmp)) {
        [System.IO.Directory]::Delete($WorkTmp, $true)
    }
}
