# Reads from or writes to a BSim database (.disdb) through the Jet 4.0 OLE DB provider.
# Must run in 32-bit PowerShell: that provider exists only for 32-bit processes (it ships with
# every Windows). Called by adapter/constructions.py with a UTF-8 JSON payload file:
#   write: {"mode": "write", "db": "...disdb",
#           "absent": [{"table": "material", "column": "sfb", "value": "MCP.M001"}, ...],
#           "rows": [{"table": "material", "values": [["sfb", "MCP.M001", "s"], ["density", 30, "d"]]}, ...]}
#     Every "absent" key must not exist; then all rows are inserted in ONE transaction.
#     Value types: s = text (empty -> NULL), d = double, i = 16-bit integer.
#   read:  {"mode": "read", "db": "...disdb", "table": "glazing_material"}
#     All rows of the table as a list of objects.
# Prints one JSON line: {"ok": true, ...} or {"ok": false, "error": "..."}.
param([Parameter(Mandatory = $true)][string]$Payload)
$ErrorActionPreference = 'Stop'
$allowed = 'building_element', 'layer', 'material', 'construction_material', 'glazing_material', 'frame_material'
$c = $null
try {
    $p = Get-Content -Raw -Encoding UTF8 -LiteralPath $Payload | ConvertFrom-Json
    $c = New-Object System.Data.OleDb.OleDbConnection("Provider=Microsoft.Jet.OLEDB.4.0;Data Source=$($p.db)")
    $c.Open()
    if ($p.mode -eq 'read') {
        if ($allowed -notcontains $p.table) { throw "table '$($p.table)' is not allowed" }
        $cmd = $c.CreateCommand(); $cmd.CommandText = "SELECT * FROM [$($p.table)]"
        $r = $cmd.ExecuteReader(); $rows = @()
        while ($r.Read()) {
            $o = [ordered]@{}
            for ($k = 0; $k -lt $r.FieldCount; $k++) {
                $v = $r.GetValue($k); if ($v -is [DBNull]) { $v = $null }
                $o[$r.GetName($k)] = $v
            }
            $rows += New-Object PSObject -Property $o
        }
        $r.Close()
        Write-Output (@{ ok = $true; rows = $rows } | ConvertTo-Json -Compress -Depth 4)
        return
    }
    foreach ($a in $p.absent) {
        if ($allowed -notcontains $a.table) { throw "table '$($a.table)' is not allowed" }
        $chk = $c.CreateCommand()
        $chk.CommandText = "SELECT COUNT(*) FROM [$($a.table)] WHERE [$($a.column)] = ?"
        [void]$chk.Parameters.AddWithValue('k', [string]$a.value)
        if ([int]$chk.ExecuteScalar() -gt 0) { throw "'$($a.value)' already exists in $($a.table).$($a.column)" }
    }
    $tx = $c.BeginTransaction()
    foreach ($row in $p.rows) {
        if ($allowed -notcontains $row.table) { throw "table '$($row.table)' is not allowed" }
        $q = $c.CreateCommand(); $q.Transaction = $tx
        $cols = @(); $marks = @()
        foreach ($v in $row.values) {
            $cols += "[$($v[0])]"; $marks += '?'
            $val = switch ($v[2]) {
                's' { if ([string]::IsNullOrEmpty([string]$v[1])) { [DBNull]::Value } else { [string]$v[1] } }
                'd' { [double]$v[1] }
                'i' { [int16]$v[1] }
                default { throw "unknown value type '$($v[2])'" }
            }
            [void]$q.Parameters.AddWithValue($v[0], $val)
        }
        $q.CommandText = "INSERT INTO [$($row.table)] (" + ($cols -join ', ') + ') VALUES (' + ($marks -join ', ') + ')'
        [void]$q.ExecuteNonQuery()
    }
    $tx.Commit()
    Write-Output (@{ ok = $true; rows = @($p.rows).Count } | ConvertTo-Json -Compress)
}
catch {
    Write-Output (@{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress)
}
finally {
    if ($c) { $c.Close() }
}
