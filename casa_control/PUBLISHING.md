# Due dispositivi, due canali

| Dispositivo | Branch | Tag | Aggiornamenti |
|---|---|---|---|
| Monitor energia ESP32 | `main` | `v1.x.x` | Manifest OTA del firmware, release GitHub **Latest** |
| Casa Control Raspberry Pi 5 | `codex/casa-control-10` | `casa-control-v0.x.x` | Canale `casa_control/releases/stable.json`, firma Ed25519 dedicata |

Non unire Casa Control in `main` per distribuire al Raspberry. Non impostare **Latest** sulle release Casa Control: il monitor originale usa `/releases/latest/download/manifest.json`. I pacchetti Raspberry hanno nomi differenti e dichiarano target `casa-control-rpi5-arm64`; il loro updater rifiuta firmware ESP32, firme sconosciute e versioni inferiori o uguali a quella installata.

## Attivazione iniziale a casa

Il vecchio pannello 0.1.0 non possiede l'updater. Un push da solo non può attivarlo da un'altra rete. Eseguire una volta dal terminale del Raspberry, con tapparelle ferme e Internet disponibile:

```bash
curl --fail --location --proto '=https' --tlsv1.2 \
  https://github.com/carlomicheluzzi/casa-monitor/releases/download/casa-control-v0.2.0/enable-remote-updates.py \
  --output /tmp/enable-casa-control-updates.py
~/casa-control/.local/casa-control/venv/bin/python /tmp/enable-casa-control-updates.py
```

Lo script della release contiene commit e SHA256 del motore di aggiornamento, oltre alla chiave pubblica. Configura due servizi **utente**, senza sudo né aperture di porte. I servizi kiosk, rete e IPv6 già installati vengono mantenuti. La prima preparazione scarica dipendenze Python e Node, quindi può richiedere diversi minuti. Una chiave pubblica già presente non viene sostituita silenziosamente.

```bash
systemctl --user status casa-control-update.timer casa-control-update.service
journalctl --user -u casa-control-update.service -n 40
```

Dopo l'attivazione, il Raspberry controlla il canale dopo tre minuti dall'avvio e ogni cinque minuti dalla fine del controllo precedente, con fino a 30 secondi di scarto. Il backend conserva l'accesso solo locale; non sono necessarie password o token GitHub sul Raspberry. La pagina Impostazioni → Aggiornamenti mostra stato e risultato dell'ultimo controllo. Per disattivare: `systemctl --user disable --now casa-control-update.timer` (un aggiornamento già avviato deve terminare).

## Preparare e pubblicare una modifica dall'ufficio

1. Lavorare su `codex/casa-control-10`, incrementare `VERSION` in `casa_control/__init__.py`. Un semplice push salva i sorgenti ed esegue CI; **non distribuisce codice di sviluppo al pannello**.
2. Eseguire i test pertinenti e committare tutti i sorgenti della release, inclusa la chiave **pubblica**. La CI Raspberry è separata e non dispone della chiave di firma.
3. Generare i pacchetti dal commit e firmare localmente:

```bash
.local/casa-control/venv312/bin/python3 casa_control/deploy/release.py
```

La chiave privata Raspberry è in `.local/casa-control-release-signing/private.pem`, esclusa da Git. È diversa da quella OTA ESP32: conservarne un backup privato. Non generare una nuova chiave per ogni versione.

4. Pubblicare prima branch e tag, poi una release in bozza con gli asset generati. Sostituire versione e commit con quelli appena verificati:

```bash
git push origin codex/casa-control-10
git tag casa-control-v0.2.0 COMMIT
git push origin casa-control-v0.2.0
gh release create casa-control-v0.2.0 \
  .local/casa-control-releases/0.2.0/casa-control-0.2.0-rpi5-arm64.tar.gz \
  .local/casa-control-releases/0.2.0/casa-control-manifest.json \
  .local/casa-control-releases/0.2.0/enable-remote-updates.py \
  .local/casa-control-releases/0.2.0/SHA256SUMS \
  --repo carlomicheluzzi/casa-monitor --target codex/casa-control-10 --verify-tag --draft --latest=false \
  --title 'Casa Control Raspberry 0.2.0' --notes-file NOTE_RELEASE
gh release edit casa-control-v0.2.0 --repo carlomicheluzzi/casa-monitor --draft=false --latest=false
```

5. Verificare download, firma e SHA256 degli asset pubblici. **Solo dopo** promuovere la release nel canale, copiando il manifest firmato in `casa_control/releases/stable.json`, committandolo e facendo push sul branch Casa Control. Verificare che GitHub Latest sia ancora una release `v…` ESP32. Il rollback a una versione precedente si pubblica come nuova versione progressiva, senza riutilizzare un tag già distribuito.

## Installazione e recupero

Il motore stabile risiede in `~/.local/share/casa-control/updater/`, usa il vecchio venv solo per verificare le firme e non viene sostituito dalle release applicative. Per aggiornare in futuro il motore stesso, eseguire deliberatamente il nuovo script di attivazione. Dipendenze applicative isolate per release: Python con versioni dirette fissate e soli wheel; Node con `npm ci` e integrity del lockfile. Non è un sistema di aggiornamento di Raspberry Pi OS, Chromium o del firmware dei dispositivi.

Le release sono in `~/.local/share/casa-control/releases/VERSIONE/`, attivate da un link `current`. Ogni release vede `.local` come link alla **stessa cartella privata esistente** `~/casa-control/.local`: storage Matter con contatori correnti, HomeKit, chiavi Sonoff, storico SQLite, zone, nomi e abilitazioni delle tre tapparelle. Non si ripristinano vecchie copie di questi dati durante un rollback. Le release non devono introdurre migrazioni dati incompatibili con la precedente senza un piano specifico.

Preparazione e download avvengono mentre la vecchia app continua a funzionare. Prima della sostituzione si bloccano nuovi comandi e si attendono quelli in corso; tapparelle in movimento o con stato scaduto rinviano l'installazione. La migrazione iniziale da 0.1.0 usa il controllo degli stati disponibile nel vecchio backend; fare questa prima attivazione senza usare i comandi sul display. Il nuovo servizio deve rispondere con versione, target e commit previsti entro circa un minuto; in caso contrario viene ripristinato il servizio precedente. Un diario su disco permette il recupero al controllo successivo dopo un'interruzione di alimentazione. Le release che falliscono l'avvio non vengono ritentate automaticamente; pubblicare una versione corretta con numero superiore.

Il controllo di salute verifica l'avvio del servizio e le importazioni delle librerie, **non** il funzionamento fisico di tutte le integrazioni o un test dei motori. Internet assente, errore di firma o download incompleto lasciano operativo il codice già installato. Le versioni precedenti vengono conservate; controllare periodicamente lo spazio della SD. Il flusso di aggiornamento non fornisce un terminale remoto né conferme dall'esterno: per diagnostica interattiva dall'ufficio serve un accesso dedicato, ad esempio VPN, da configurare separatamente.

## Stato del collaudo

Firma, isolamento dei file, estrazione, selezione del canale, rinvio con motori incerti, attivazione, recupero e rollback hanno test con rete e servizi simulati. Il primo aggiornamento e il rollback fisico sul Raspberry di casa richiedono ancora un collaudo: non sono dichiarati eseguiti dall'ufficio.
