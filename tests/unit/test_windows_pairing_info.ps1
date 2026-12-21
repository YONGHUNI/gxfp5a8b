# Run with pwsh -NoProfile -File tests/unit/test_windows_pairing_info.ps1
# All Windows queries are simulated, including registry and INF access.
$ErrorActionPreference = 'Stop'
$probe = [IO.Path]::GetFullPath("$PSScriptRoot/../../tools/windows_pairing_info.ps1")
function Get-PnpDevice { param([switch]$PresentOnly)
    [pscustomobject]@{ InstanceId = 'ACPI\GXFP5A8B\PRIVATE' }
}
function Get-PnpDeviceProperty { param($InstanceId, $KeyName)
    [pscustomobject]@{ Data = $inf }
}
function Join-Path { param($Path,$ChildPath) return $ChildPath }
function Get-FileHash { param($Algorithm, $LiteralPath)
    $counter.Reads++
    [pscustomobject]@{ Hash = $hash }
}
function Get-Item { param($LiteralPath)
    if ($denied) { throw 'PRIVATE denied' }
    $key = [pscustomobject]@{}
    $key | Add-Member ScriptMethod GetSubKeyNames { $names }
    $key | Add-Member ScriptMethod GetValue { param($name)
        if ($name -eq 'SensorMode') { return 1 }
        if ($name -eq 'SecureFingerprint') { return $secure }
        throw 'Unexpected field'
    }
    return $key
}
$inf = 'oem129.inf'
$hash = 'C17EFFCCBD2E94DA8D6CBE6AE745E563B444DD8FA10B04262E6A6716D5A0EAB0'
$names = @('0')
$counter = @{Reads=0}
$r = & $probe
if ($r.CatalogInfMatch -ne '3.1.100.290' -or $r.Config1 -ne $false -or
    $r.SecureFingerprint -ne 'absent' -or $r.SensorMode0 -ne 1) { throw 'baseline' }
$names = @('0','1','PRIVATE')
$secure = 1
$hash = 'PRIVATE'
$r = & $probe
if ($r.CatalogInfMatch -ne 'different' -or !$r.Config1 -or $r.OtherConfigCount -ne 1 -or
    $r.SecureFingerprint -ne 1 -or ($r | ConvertTo-Json) -match 'PRIVATE') { throw 'alternate' }
$denied = $true
$inf = '../PRIVATE.inf'
$r = & $probe
if ($r.Config1 -ne 'unknown' -or $r.SecureFingerprint -ne 'unknown' -or
    $r.CatalogInfMatch -ne 'unknown' -or $counter.Reads -ne 2) { throw 'access' }
'PASS: baseline, alternate, unavailable and redacted output'
