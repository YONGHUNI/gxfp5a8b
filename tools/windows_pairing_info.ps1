# Read-only Windows PowerShell check. No device commands or biometric API calls.
# Output omits instance paths, raw registry data, serial numbers and file hashes.
& {
    $ErrorActionPreference = 'Stop'
    $known = @{
        'c17effccbd2e94da8d6cbe6ae745e563b444dd8fa10b04262e6a6716d5a0eab0' = '3.1.100.290'
        'cd3d5568356e2dc38409d48f1959949756995f9ae1aa7b808917751cecfcfe88' = '3.1.100.310'
        '8465f8988176be2b12506125e69fe7d67fef55d50103ad86af7d7d1f075d5b8a' = '3.1.100.320'
    }
    try {
        $devices = @(Get-PnpDevice -PresentOnly | Where-Object {
            $_.InstanceId -like 'ACPI\GXFP5A8B\*'
        })
    } catch { 'PnP query unavailable'; return }
    if ($devices.Count -ne 1) { 'Expected one present GXFP5A8B'; return }
    $id = $devices[0].InstanceId
    $result = [ordered]@{
        CatalogInfMatch = 'unknown'
        SecureFingerprint = 'unknown'
        Config0 = 'unknown'
        Config1 = 'unknown'
        OtherConfigCount = 'unknown'
        SensorMode0 = 'unknown'
    }
    try {
        $inf = (Get-PnpDeviceProperty -InstanceId $id -KeyName 'DEVPKEY_Device_DriverInfPath').Data
        if ($inf -is [string] -and $inf -match '\Aoem[0-9]+\.inf\z') {
            $path = Join-Path $env:SystemRoot "INF\$inf"
            $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash
            if ($known.ContainsKey($hash)) { $result.CatalogInfMatch = $known[$hash] }
            else { $result.CatalogInfMatch = 'different' }
        }
    } catch { $result.CatalogInfMatch = 'unknown' }

    $path = "HKLM:\SYSTEM\CurrentControlSet\Enum\$id\Device Parameters\WinBio\Configurations"
    try {
        $key = Get-Item -LiteralPath $path
        $names = @($key.GetSubKeyNames())
        $result.Config0 = $names -contains '0'
        $result.Config1 = $names -contains '1'
        $result.OtherConfigCount = @($names | Where-Object { $_ -notin '0','1' }).Count
        $secure = $key.GetValue('SecureFingerprint')
        if ($null -eq $secure) { $result.SecureFingerprint = 'absent' }
        elseif ($secure -is [int] -and $secure -in 0,1) { $result.SecureFingerprint = $secure }
        if ($result.Config0) {
            $mode = (Get-Item -LiteralPath "$path\0").GetValue('SensorMode')
            if ($mode -is [int] -and $mode -in 1,2) { $result.SensorMode0 = $mode }
        }
    } catch { # Keep unreadable fields unknown.
    }
    [pscustomobject]$result
}
