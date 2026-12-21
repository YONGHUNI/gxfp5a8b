# Paste into a normal Windows PowerShell session. No files or settings changed.
& {
    $devices = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
        Where-Object { $_.InstanceId -like 'ACPI\GXFP5A8B\*' })
    if (!$devices.Count) { 'GXFP5A8B not found or query unavailable'; return }
    foreach ($dev in $devices) {
        $result = [ordered]@{ Status = $dev.Status }
        foreach ($name in 'DriverProvider','DriverVersion','DriverInfPath','DriverInfSection','Service','Class') {
            $prop = Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName "DEVPKEY_Device_$name" -ErrorAction SilentlyContinue
            $result[$name] = $prop.Data
        }
        [pscustomobject]$result | Format-List
    }
}
