# Collecte DNS locale - SecuriLog

Ce collecteur lit uniquement les nouveaux evenements 3008 du journal
Microsoft-Windows-DNS-Client/Operational du PC sur lequel il est lance.
Il ne lit pas l'historique du navigateur et ne contacte pas les sites.

## Donnees
- service : windows-dns
- data_origin : windows_real (filtre Windows reel existant)
- dns.question.name : domaine demande
- dns.question.type : type numerique Windows
- dns.response_code : statut numerique Windows sous forme de texte
- dns.resolved_answers : reponses brutes Windows (pas preuve de connexion)
- dns.resolution_outcome : success / failure / unknown pour la resolution DNS
- event.outcome : unknown, pour ne pas melanger DNS et indicateurs de connexion
- log.level : info, ou warning pour une resolution dont le statut est non nul

Le domaine et le statut sont aussi places dans message pour la recherche existante.

## Installation
Dans Ubuntu/WSL :
    cd ~/securilog-bigdata
    python3 /mnt/c/Users/LENOVO/Downloads/installer_collecte_dns_securilog.py
    docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml up -d

Dans une NOUVELLE fenetre PowerShell Windows administrateur :
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "\\wsl.localhost\Ubuntu\home\ibtissem\securilog-bigdata\scripts\collecter_windows_dns.ps1" -OutputDirectory "\\wsl.localhost\Ubuntu\home\ibtissem\securilog-bigdata\data\windows-real" -EnableDnsLog

Le parametre -EnableDnsLog active uniquement ce journal s'il est desactive.
Le collecteur verifie le nom du journal et s'arrete avec une erreur s'il est absent.
Les collecteurs d'authentification et systeme/application peuvent rester ouverts.

## Verification
Dans une DEUXIEME fenetre PowerShell :
    Resolve-DnsName google.com -Type A -DnsOnly
    Resolve-DnsName youtube.com -Type A -DnsOnly

Ces commandes sont des demandes DNS de test, pas des visites de sites.
Apres quelques secondes, rechercher dans SecuriLog :
    Service : windows-dns
    Resultat : Tous
    Origine : Windows reel (ou Toutes)
    Niveau, Code, dates : vides
    Mot-cle : google (facultatif)

Dans Ubuntu/WSL :
    tail -n 2 ~/securilog-bigdata/data/windows-real/windows-dns-live.jsonl

La collecte utilise le montage et le pipeline windows-live existants, sans modification.
Fichier : data/windows-real/windows-dns-live.jsonl
Reprise : data/windows-real/windows-dns-live.checkpoint
Ctrl+C arrete ce collecteur. Relancer la meme commande reprend apres la derniere
position enregistree ; le premier lancement ignore les anciens evenements.
Conserver ensemble le fichier JSONL et le checkpoint.

## Limites
Les domaines peuvent venir d'applications en arriere-plan, de prechargements
ou du cache. Ils ne prouvent pas une visite, ni la reception d'une page.
Les requetes DNS chiffrees gerees directement par un navigateur, un VPN ou une
autre application peuvent echapper au journal Windows.
Une resolution reussie ne signifie pas une connexion Web reussie.
Le script reste au premier plan : fermeture, veille ou arret du PC interrompent
la collecte. Le journal Windows est borne : une absence prolongee peut causer
la perte d'evenements deja ecrases. Un avertissement signale une lacune detectable.
Une interruption pendant une ecriture peut demander une restauration de la
derniere ligne. Il ne s'agit pas d'une garantie exactement une fois jusqu'a ES.
Les enregistrements DNS peuvent etre nombreux : surveiller la taille du JSONL.

## Arret de la journalisation DNS (facultatif)
Apres Ctrl+C, si ce journal etait desactive avant cette installation et si
aucun autre outil n'en a besoin, dans PowerShell administrateur :
    wevtutil sl Microsoft-Windows-DNS-Client/Operational /e:false
Ne pas supprimer les donnees pour arreter le collecteur.

## Sources techniques
https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/wevtutil
https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.diagnostics/get-winevent?view=powershell-5.1
https://learn.microsoft.com/en-us/powershell/module/dnsclient/resolve-dnsname
https://github.com/palantir/windows-event-forwarding/blob/master/wef-subscriptions/DNS.xml

Validation : installation et reprise de l'installateur verifiees sur des fichiers
de test. L'execution du collecteur Windows doit etre validee sur le PC cible.
