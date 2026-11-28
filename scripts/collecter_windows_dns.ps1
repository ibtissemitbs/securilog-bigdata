#Requires -Version 5.1
#Requires -RunAsAdministrator
param(
    [Parameter(Mandatory=$true)][string]$OutputDirectory,
    [ValidateRange(1,60)][int]$IntervalSeconds = 5,
    [switch]$EnableDnsLog
)
# SecuriLog DNS v1 - demandes DNS locales, pas historique de navigation.
$ErrorActionPreference = 'Stop'
$journal = 'Microsoft-Windows-DNS-Client/Operational'
$utf8 = New-Object System.Text.UTF8Encoding($false)
function Lire-Dns {
    param([string]$XPath = '', [int]$Maximum = 500, [switch]$AncienPremier)
    try {
        $options = @{ LogName=$journal; MaxEvents=$Maximum; ErrorAction='Stop' }
        if ($XPath) { $options['FilterXPath'] = $XPath }
        if ($AncienPremier) { $options['Oldest'] = $true }
        Get-WinEvent @options
    } catch {
        if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }
    }
}
[System.IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null
$verrou = [System.IO.File]::Open((Join-Path $OutputDirectory 'windows-dns-live.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    try { $configuration = Get-WinEvent -ListLog $journal -ErrorAction Stop }
    catch { throw "Journal DNS client indisponible : $journal. Copier cette erreur pour diagnostic. Aucun autre collecteur modifie." }
    if (-not $configuration.IsEnabled) {
        if (-not $EnableDnsLog) { throw 'Journal DNS desactive. Relancer avec -EnableDnsLog pour activer sa journalisation.' }
        & "$env:SystemRoot\System32\wevtutil.exe" sl $journal /e:true
        if ($LASTEXITCODE -ne 0) { throw 'Activation du journal DNS refusee par Windows.' }
        $configuration = Get-WinEvent -ListLog $journal -ErrorAction Stop
        if (-not $configuration.IsEnabled) { throw 'Le journal DNS reste desactive.' }
        Write-Host 'Journal DNS client active. Il restera active apres Ctrl+C.' -ForegroundColor Yellow
    }
    $fichier = Join-Path $OutputDirectory 'windows-dns-live.jsonl'
    $etat = Join-Path $OutputDirectory 'windows-dns-live.checkpoint'
    $position = [long]0
    $etatExiste = Test-Path -LiteralPath $etat
    $logsExistent = (Test-Path -LiteralPath $fichier) -and (Get-Item -LiteralPath $fichier).Length -gt 0
    $etatValide = $false
    if ($etatExiste) {
        try {
            $checkpoint = [System.IO.File]::ReadAllText($etat) | ConvertFrom-Json
            if ($checkpoint.host -ne $env:COMPUTERNAME -or $checkpoint.channel -ne $journal) {
                throw 'Checkpoint associe a une autre machine ou un autre journal.'
            }
            $etatValide = [long]::TryParse([string]$checkpoint.record_id, [ref]$position)
            $etatValide = $etatValide -and $position -ge 0
        } catch {
            Write-Warning 'Checkpoint illisible : tentative de reprise depuis la derniere ligne complete.'
        }
        if (-not $etatValide) { $position = [long]0 }
    }
    if ($logsExistent) {
        $lecture = [System.IO.File]::Open($fichier, 'Open', 'Read', 'ReadWrite')
        try {
            [void]$lecture.Seek(-1, 'End')
            if ($lecture.ReadByte() -ne 10) { throw "Derniere ligne incomplete dans $fichier. Restaurer le fichier avant reprise." }
        } finally { $lecture.Dispose() }
        $dernier = Get-Content -LiteralPath $fichier -Tail 1 -Encoding UTF8 | ConvertFrom-Json
        if ($dernier.host.name -ne $env:COMPUTERNAME -or $dernier.winlog.channel -ne $journal -or $dernier.service -ne 'windows-dns') {
            throw 'Fichier DNS associe a une autre collecte.'
        }
        $record = [long]$dernier.winlog.record_id
        if ($record -le 0) { throw 'Identifiant de reprise DNS invalide.' }
        $position = [Math]::Max($position, $record)
    } elseif ($etatExiste -and -not $etatValide) {
        throw 'Checkpoint inutilisable et absence de logs : restaurer les fichiers de collecte.'
    } elseif ($etatExiste -and $position -gt 0 -and -not (Test-Path -LiteralPath $fichier)) {
        throw 'Fichier DNS manquant alors qu un checkpoint existe. Restaurer les fichiers de collecte.'
    } elseif (-not $etatExiste) {
        $recents = @(Lire-Dns -Maximum 1)
        if ($recents.Count -gt 0) { $position = [long]$recents[0].RecordId }
        Write-Host 'Premier lancement : seuls les nouveaux evenements DNS seront collectes.'
    }
    if (-not (Test-Path -LiteralPath $fichier)) { [System.IO.File]::WriteAllText($fichier, '', $utf8) }
    function Sauver-Position {
        $objet = @{ host=$env:COMPUTERNAME; channel=$journal; record_id=$position }
        [System.IO.File]::WriteAllText($etat, ($objet | ConvertTo-Json -Compress), $utf8)
    }
    Sauver-Position
    Write-Host ("Collecte DNS active -> {0} (apres record {1})" -f $fichier, $position) -ForegroundColor Green
    Write-Host 'Laisser cette fenetre ouverte. Ctrl+C arrete le collecteur.'
    Write-Host 'Domaines demandes par Windows et ses applications ; pas les pages ou videos consultees.'
    while ($true) {
        $recents = @(Lire-Dns -Maximum 1)
        if ($recents.Count -gt 0 -and [long]$recents[0].RecordId -lt $position) {
            throw 'Journal DNS reinitialise. Conserver les anciens fichiers et choisir un nouveau dossier de collecte avant reprise.'
        }
        $anciens = @(Lire-Dns -Maximum 1 -AncienPremier)
        if ($anciens.Count -gt 0 -and $position -gt 0 -and [long]$anciens[0].RecordId -gt ($position + 1)) {
            Write-Warning 'Des evenements ont quitte le journal Windows avant leur lecture : une partie de la collecte est manquante.'
        }
        $xpath = "*[System[(EventID=3008) and (EventRecordID > $position)]]"
        $evenements = @(Lire-Dns -XPath $xpath -Maximum 500 -AncienPremier)
        foreach ($ev in $evenements) {
            [xml]$xml = $ev.ToXml()
            $champs = @{}
            foreach ($d in $xml.Event.EventData.Data) {
                $nom = $d.GetAttribute('Name')
                if ($nom) { $champs[$nom] = [string]$d.InnerText }
            }
            $domaine = [string]$champs['QueryName']
            if ([string]::IsNullOrWhiteSpace($domaine)) {
                throw ("QueryName absent pour record {0}. Arret sans avancer le checkpoint : transmettre cette erreur." -f $ev.RecordId)
            }
            $statut = [string]$champs['QueryStatus']
            $niveau = 'info'
            $resolution = 'unknown'
            if ($statut -eq '0') { $resolution = 'success' }
            elseif (-not [string]::IsNullOrWhiteSpace($statut)) { $resolution = 'failure'; $niveau = 'warning' }
            $doc = [ordered]@{
                '@timestamp' = $ev.TimeCreated.ToUniversalTime().ToString('o')
                event_id = "windows-real-$($env:COMPUTERNAME)-DNS-$($ev.RecordId)"
                service = 'windows-dns'
                data_origin = 'windows_real'
                event = @{ code=[string]$ev.Id; category='network'; dataset='windows.dns'; outcome='unknown'; provider=[string]$ev.ProviderName }
                log = @{ level=$niveau }
                host = @{ name=$env:COMPUTERNAME }
                winlog = @{ channel=$journal; record_id=[long]$ev.RecordId; provider_name=[string]$ev.ProviderName }
                dns = @{ question=@{ name=$domaine; type=[string]$champs['QueryType'] }; response_code=$statut; resolved_answers=[string]$champs['QueryResults']; resolution_outcome=$resolution }
                message = "Demande DNS : $domaine | type $($champs['QueryType']) | statut Windows $statut | resolution $resolution"
            }
            $json = $doc | ConvertTo-Json -Depth 8 -Compress
            [System.IO.File]::AppendAllText($fichier, $json + "`n", $utf8)
            $position = [long]$ev.RecordId
            Sauver-Position
            Write-Host ("{0} | windows-dns | {1} | {2} | record {3}" -f $doc['@timestamp'], $domaine, $resolution, $ev.RecordId)
        }
        if ($evenements.Count -lt 500) { Start-Sleep -Seconds $IntervalSeconds }
    }
} finally { $verrou.Dispose() }
