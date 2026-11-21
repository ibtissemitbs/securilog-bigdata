#Requires -Version 5.1
#Requires -RunAsAdministrator
param(
    [Parameter(Mandatory=$true)][string]$OutputDirectory,
    [ValidateRange(1,60)][int]$IntervalSeconds = 5,
    [ValidateRange(0,1000)][int]$InitialCount = 100
)
# SecuriLog collecte systeme et application v1
$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
[System.IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null
function Lire-Evenements {
    param([string]$Journal, [string]$XPath = '', [int]$Maximum = 500, [switch]$AncienPremier)
    try {
        $options = @{ LogName=$Journal; MaxEvents=$Maximum; ErrorAction='Stop' }
        if ($XPath) { $options['FilterXPath'] = $XPath }
        if ($AncienPremier) { $options['Oldest'] = $true }
        Get-WinEvent @options
    } catch {
        if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }
    }
}
$verrou = [System.IO.File]::Open((Join-Path $OutputDirectory 'windows-system-application.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $collectes = @()
    foreach ($journal in @('System','Application')) {
        $nom = $journal.ToLowerInvariant()
        $fichier = Join-Path $OutputDirectory ("windows-$nom-live.jsonl")
        $etat = Join-Path $OutputDirectory ("windows-$nom-live.checkpoint")
        $position = [long]0
        $etatExiste = Test-Path -LiteralPath $etat
        $logsExistent = (Test-Path -LiteralPath $fichier) -and (Get-Item -LiteralPath $fichier).Length -gt 0
        $etatValide = $false
        if ($etatExiste) {
            $etatValide = [long]::TryParse([System.IO.File]::ReadAllText($etat).Trim(), [ref]$position)
            $etatValide = $etatValide -and $position -ge 0
            if (-not $etatValide) { $position = [long]0 }
        }
        if ($logsExistent) {
            $lecture = [System.IO.File]::Open($fichier, 'Open', 'Read', 'ReadWrite')
            try {
                [void]$lecture.Seek(-1, 'End')
                if ($lecture.ReadByte() -ne 10) { throw "Derniere ligne incomplete dans $fichier. Restaurer le fichier avant de reprendre." }
            } finally { $lecture.Dispose() }
            $dernierLog = Get-Content -LiteralPath $fichier -Tail 1 -Encoding UTF8 | ConvertFrom-Json
            if ($dernierLog.host.name -ne $env:COMPUTERNAME -or $dernierLog.winlog.channel -ne $journal -or $dernierLog.data_origin -ne 'windows_real') {
                throw "Le fichier $fichier appartient a une autre collecte."
            }
            $record = [long]$dernierLog.winlog.record_id
            if ($record -le 0) { throw "Identifiant de reprise invalide dans $fichier." }
            # La derniere ligne complete est authoritative apres un checkpoint interrompu.
            $position = [Math]::Max($position, $record)
        } elseif ($etatExiste -and ((-not $etatValide) -or $position -gt 0)) {
            throw "Checkpoint sans logs exploitables : restaurer ensemble $fichier et $etat."
        } elseif (-not $etatExiste) {
            if ($InitialCount -gt 0) {
                $amorces = @(Lire-Evenements -Journal $journal -Maximum $InitialCount | Sort-Object RecordId)
                if ($amorces.Count -gt 0) { $position = [long]$amorces[0].RecordId - 1 }
                Write-Host ("{0} : reprise initiale des {1} derniers evenements disponibles, puis collecte continue." -f $journal, $amorces.Count)
            } else {
                $recents = @(Lire-Evenements -Journal $journal -Maximum 1)
                if ($recents.Count -gt 0) { $position = [long]$recents[0].RecordId }
            }
        }
        if (-not (Test-Path -LiteralPath $fichier)) { [System.IO.File]::WriteAllText($fichier, '', $utf8) }
        # Ne pas sauvegarder la position d'amorcage avant la premiere ligne :
        # une interruption ici doit simplement recommencer l'amorcage borne.
        $collectes += @{ Journal=$journal; Service="windows-$nom"; Fichier=$fichier; Etat=$etat; Position=$position }
        Write-Host ("Collecte prete : {0} -> {1} (apres record {2})" -f $journal, $fichier, $position) -ForegroundColor Green
    }
    Write-Host 'Collecte active. Ctrl+C pour arreter. Le collecteur authentification peut rester ouvert.'
    while ($true) {
        $retard = $false
        foreach ($collecte in $collectes) {
            $journal = $collecte.Journal
            $recents = @(Lire-Evenements -Journal $journal -Maximum 1)
            if ($recents.Count -gt 0 -and [long]$recents[0].RecordId -lt $collecte.Position) {
                throw "Journal $journal reinitialise. Conserver les anciens fichiers et choisir un nouveau dossier de collecte."
            }
            $xpath = "*[System[EventRecordID > $($collecte.Position)]]"
            $evenements = @(Lire-Evenements -Journal $journal -XPath $xpath -Maximum 500 -AncienPremier)
            foreach ($ev in $evenements) {
                $niveau = switch ([int]$ev.Level) {
                    1 { 'critical' }
                    2 { 'error' }
                    3 { 'warning' }
                    4 { 'info' }
                    5 { 'debug' }
                    default { 'unknown' }
                }
                $texte = $null
                try { $texte = $ev.FormatDescription() } catch { $texte = $null }
                if ([string]::IsNullOrWhiteSpace($texte)) { $texte = "Evenement $($ev.Id) du fournisseur $($ev.ProviderName) (message indisponible)." }
                $doc = [ordered]@{
                    '@timestamp' = $ev.TimeCreated.ToUniversalTime().ToString('o')
                    event_id = "windows-real-$($env:COMPUTERNAME)-$journal-$($ev.RecordId)"
                    service = $collecte.Service
                    data_origin = 'windows_real'
                    event = @{ code=[string]$ev.Id; outcome='unknown'; dataset="windows.$($journal.ToLowerInvariant())"; provider=[string]$ev.ProviderName }
                    log = @{ level=$niveau }
                    host = @{ name=$env:COMPUTERNAME }
                    winlog = @{ channel=$journal; record_id=[long]$ev.RecordId; provider_name=[string]$ev.ProviderName }
                    message = $texte
                }
                $json = $doc | ConvertTo-Json -Depth 8 -Compress
                [System.IO.File]::AppendAllText($collecte.Fichier, $json + "`n", $utf8)
                $collecte.Position = [long]$ev.RecordId
                # Ecriture directe compatible avec le partage WSL, sans Move-Item.
                [System.IO.File]::WriteAllText($collecte.Etat, [string]$collecte.Position, $utf8)
                Write-Host ("{0} | {1} | {2} | code {3} | record {4}" -f $doc['@timestamp'], $collecte.Service, $niveau, $ev.Id, $ev.RecordId)
            }
            if ($evenements.Count -eq 500) { $retard = $true }
        }
        if (-not $retard) { Start-Sleep -Seconds $IntervalSeconds }
    }
} finally { $verrou.Dispose() }
