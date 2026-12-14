# Adds one building element (build-up) with its layers to a BSim database (.disdb).
# Must run in 32-bit PowerShell: the Jet 4.0 OLE DB provider that opens Access 97/2000 files
# exists only for 32-bit processes. Called by adapter/constructions.py with a JSON payload file:
#   {"db": "...disdb", "sfb": "...", "name": "...", "unit": "", "lifetime": 0,
#    "layers": [{"made_of": "m11", "thickness": 0.1, "resistance": 0, "order": 0}, ...]}
# All rows are written in one transaction; an existing sfb is refused. Prints one JSON line.
param([Parameter(Mandatory = $true)][string]$Payload)
$ErrorActionPreference = 'Stop'
$c = $null
try {
    $p = Get-Content -Raw -Encoding UTF8 -LiteralPath $Payload | ConvertFrom-Json
    $c = New-Object System.Data.OleDb.OleDbConnection("Provider=Microsoft.Jet.OLEDB.4.0;Data Source=$($p.db)")
    $c.Open()
    $chk = $c.CreateCommand()
    $chk.CommandText = 'SELECT COUNT(*) FROM building_element WHERE sfb = ?'
    [void]$chk.Parameters.AddWithValue('sfb', [string]$p.sfb)
    if ([int]$chk.ExecuteScalar() -gt 0) { throw "sfb '$($p.sfb)' already exists in the database" }
    $chk.CommandText = 'SELECT COUNT(*) FROM layer WHERE part_of = ?'
    if ([int]$chk.ExecuteScalar() -gt 0) { throw "the database already has layers for sfb '$($p.sfb)'" }
    $tx = $c.BeginTransaction()
    $e = $c.CreateCommand(); $e.Transaction = $tx
    $e.CommandText = 'INSERT INTO building_element (sfb, name, unit, lifetime) VALUES (?, ?, ?, ?)'
    [void]$e.Parameters.AddWithValue('sfb', [string]$p.sfb)
    [void]$e.Parameters.AddWithValue('name', [string]$p.name)
    $u = if ([string]::IsNullOrEmpty([string]$p.unit)) { [DBNull]::Value } else { [string]$p.unit }
    [void]$e.Parameters.AddWithValue('unit', $u)
    [void]$e.Parameters.AddWithValue('lifetime', [double]$p.lifetime)
    [void]$e.ExecuteNonQuery()
    foreach ($l in $p.layers) {
        $q = $c.CreateCommand(); $q.Transaction = $tx
        $q.CommandText = 'INSERT INTO layer (part_of, made_of, resistance, thickness, [order]) VALUES (?, ?, ?, ?, ?)'
        [void]$q.Parameters.AddWithValue('part_of', [string]$p.sfb)
        [void]$q.Parameters.AddWithValue('made_of', [string]$l.made_of)
        [void]$q.Parameters.AddWithValue('resistance', [double]$l.resistance)
        [void]$q.Parameters.AddWithValue('thickness', [double]$l.thickness)
        [void]$q.Parameters.AddWithValue('order', [int16]$l.order)
        [void]$q.ExecuteNonQuery()
    }
    $tx.Commit()
    Write-Output (@{ ok = $true; layers = @($p.layers).Count } | ConvertTo-Json -Compress)
}
catch {
    Write-Output (@{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress)
}
finally {
    if ($c) { $c.Close() }
}
