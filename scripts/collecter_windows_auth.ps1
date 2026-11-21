#Requires -Version 5.1
#Requires -RunAsAdministrator
param(
    [Parameter(Mandatory=$true)][string]$OutputDirectory,
    [ValidateRange(1,60)][int]$IntervalSeconds = 5
)
# SecuriLog checkpoint WSL v2
$ErrorActionPreference = 'Stop'
$encodage = New-Object System.Text.UTF8Encoding($false)
[System.IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null
$sortie = Join-Path $OutputDirectory 'windows-auth-live.jsonl'
$etat = Join-Path $OutputDirectory 'windows-auth-live.checkpoint'
$verrou = Join-Path $OutputDirectory 'windows-auth-live.lock'
# Un seul collecteur pour ce fichier.
$lockStream = [System.IO.File]::Open($verrou, 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $dernier = Get-WinEvent -LogName Security -MaxEvents 1
    $position = [long]$dernier.RecordId
    if (Test-Path $etat) {
        $texteEtat = [System.IO.File]::ReadAllText($etat).Trim()
        $positionLue = [long]0
        if ([long]::TryParse($texteEtat, [ref]$positionLue) -and $positionLue -ge 0) {
            $position = $positionLue
        } elseif ((Test-Path $sortie) -and (Get-Item $sortie).Length -gt 0) {
            # La derniere ligne JSONL complete restaure la position plus bas.
            $position = [long]0
            Write-Warning 'Checkpoint incomplet : reprise depuis la derniere ligne du fichier JSONL.'
        } else {
            throw 'Checkpoint illisible sans logs de reprise : restaurer les deux fichiers ensemble.'
        }
    }
    if ((Test-Path $sortie) -and (Get-Item $sortie).Length -gt 0) {
        $lecture = [System.IO.File]::Open($sortie, 'Open', 'Read', 'ReadWrite')
        try {
            [void]$lecture.Seek(-1, 'End')
            if ($lecture.ReadByte() -ne 10) {
                throw 'Derniere ligne incomplete : arret pour proteger le fichier. Ne pas effacer le checkpoint.'
            }
        } finally { $lecture.Dispose() }
        $ligne = Get-Content -LiteralPath $sortie -Tail 1 -Encoding UTF8 | ConvertFrom-Json
        if ($ligne.host.name -ne $env:COMPUTERNAME -or $ligne.data_origin -ne 'windows_real') {
            throw 'Le fichier appartient a une autre collecte. Choisir un dossier distinct.'
        }
        if (Test-Path $etat) {
            $position = [Math]::Max($position, [long]$ligne.winlog.record_id)
        } else {
            $position = [long]$ligne.winlog.record_id
        }
    } elseif ((Test-Path $etat) -and -not (Test-Path $sortie)) {
        throw 'Le checkpoint existe mais le fichier de logs est vide ou absent. Restaurer les deux ensemble.'
    }
    if ([long]$dernier.RecordId -lt $position) {
        throw 'Journal Security reinitialise : utiliser un nouveau dossier pour ce nouveau journal.'
    }
    if (-not (Test-Path $sortie)) {
        [System.IO.File]::WriteAllText($sortie, '', $encodage)
    }
    [System.IO.File]::WriteAllText($etat, [string]$position, $encodage)
    Write-Host "Collecte active : $sortie" -ForegroundColor Green
    Write-Host "Reprise apres EventRecordID=$position ; Ctrl+C pour arreter."
    Write-Host 'Premier lancement : seuls les evenements futurs sont collectes (4624 et 4625).'
    while ($true) {
        $recent = Get-WinEvent -LogName Security -MaxEvents 1
        if ([long]$recent.RecordId -lt $position) {
            throw 'Journal Security reinitialise. Collecte arretee : utiliser un nouveau dossier.'
        }
        $xpath = "*[System[(EventID=4624 or EventID=4625) and EventRecordID > $position]]"
        $evenements = @()
        try {
            $evenements = @(Get-WinEvent -LogName Security -FilterXPath $xpath -Oldest -MaxEvents 500)
        } catch {
            if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }
        }
        foreach ($ev in $evenements) {
            [xml]$xml = $ev.ToXml()
            $champs = @{}
            foreach ($champ in $xml.Event.EventData.Data) {
                $champs[[string]$champ.Name] = [string]$champ.'#text'
            }
            $succes = $ev.Id -eq 4624
            $resultat = if ($succes) { 'success' } else { 'failure' }
            $niveau = if ($succes) { 'info' } else { 'error' }
            $message = if ($succes) { 'Authentification Windows reussie' } else { 'Authentification Windows echouee' }
            $doc = [ordered]@{
                '@timestamp' = $ev.TimeCreated.ToUniversalTime().ToString('o')
                event_id = "windows-real-$($env:COMPUTERNAME)-$($ev.RecordId)"
                service = 'windows'
                data_origin = 'windows_real'
                event = @{ category = 'authentication'; code = [string]$ev.Id; outcome = $resultat }
                log = @{ level = $niveau }
                host = @{ name = $env:COMPUTERNAME }
                winlog = @{ channel = 'Security'; record_id = [long]$ev.RecordId; logon_type = $champs['LogonType'] }
                message = $message
            }
            if ($champs['TargetUserName']) { $doc['user'] = @{ name = $champs['TargetUserName']; domain = $champs['TargetDomainName'] } }
            if ($champs['IpAddress'] -and $champs['IpAddress'] -ne '-') { $doc['source'] = @{ ip = $champs['IpAddress'] } }
            $json = $doc | ConvertTo-Json -Depth 8 -Compress
            # Ajouter puis fermer le fichier avant d'avancer le checkpoint.
            [System.IO.File]::AppendAllText($sortie, $json + "`n", $encodage)
            $position = [long]$ev.RecordId
            [System.IO.File]::WriteAllText($etat, [string]$position, $encodage)
            Write-Host ("{0} | {1} | {2} | record {3}" -f $doc['@timestamp'], $ev.Id, $resultat, $position)
        }
        if ($evenements.Count -lt 500) { Start-Sleep -Seconds $IntervalSeconds }
    }
} finally { $lockStream.Dispose() }
