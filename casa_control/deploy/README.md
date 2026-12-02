# Raspberry Pi 5 · Casa Control

Per il Raspberry già installato, gli aggiornamenti dall'ufficio si attivano una sola volta seguendo [Aggiornamenti firmati Casa Control](../PUBLISHING.md). Dopo questa attivazione il pannello scarica il proprio canale GitHub senza dipendere dal Mac e senza condividere quello del monitor ESP32. La procedura sottostante resta la prima installazione manuale.

Installazione collaudata su Raspberry Pi OS 64 bit, Debian 13 Trixie, desktop Wayland/labwc. Display Waveshare HDMI 1280×800 e touch USB. Il Raspberry esegue backend e interfaccia autonomamente; il Mac non deve rimanere acceso.

## Preparazione

Con il proprio utente sul Raspberry:

```bash
sudo apt-get update
sudo apt-get install --no-install-recommends chromium python3-venv avahi-utils libnss-mdns libatomic1 network-manager-gnome curl ca-certificates
sudo raspi-config nonint do_boot_behaviour B4
sudo raspi-config nonint do_blanking 1
sudo loginctl enable-linger "$USER"
```

Copiare il codice in una cartella dell'utente, insieme ai tre moduli `lan_inventory.py`, `bticino_probe.py`, `sonoff_probe.py`. Trasferire **via SSH** soltanto i file privati necessari, mantenendoli esclusi da Git e con permessi riservati:

- `.local/home-inventory.json` e preferenze/associazioni in `.local/casa-control/`.
- `.local/bticino/pairing.json` e `last-readings.json` per l'indirizzo iniziale; identità del gateway sempre verificata.
- `.local/sonoff/device-keys.json` e sorgenti/licenza del provider in `.local/sonoff-tools/provider/`.
- `.local/tado/device-labels.json` e **tutta** `.local/tado/storage/`.

Spegnere il controller sul Mac **prima** di migrare la fabric Tado. Non avviare contemporaneamente due copie della stessa fabric. Dopo il primo utilizzo sul Raspberry, non ricopiare dal Mac lo storage Matter: contiene contatori e stato operativo che avanzano. Nessun reset dei dispositivi è richiesto.

Da un terminale della sessione desktop del Raspberry:

```bash
cd ~/casa-control
python3 casa_control/deploy/install_user.py
```

L'installer scarica Node ARM64 22.23.5 dal sito ufficiale, verifica SHA256, crea un ambiente Python separato, installa le dipendenze Matter dal lockfile e configura i servizi dell'utente. Il backend è abilitato all'avvio mediante systemd e linger; il kiosk parte quando labwc ha inizializzato il display. Un servizio terminato viene riavviato automaticamente. Non dipende dalla disponibilità della rete domestica o di Internet.

## Uso e manutenzione

```bash
systemctl --user status casa-control.service casa-control-kiosk.service
systemctl --user restart casa-control.service
systemctl --user restart casa-control-kiosk.service
# Per accedere temporaneamente al desktop:
systemctl --user stop casa-control-kiosk.service
# Per tornare al pannello:
systemctl --user start casa-control-kiosk.service
```

Il server ascolta solo su `127.0.0.1:8780`; per la manutenzione dal Mac usare un tunnel SSH. Il browser mantiene la sandbox Chromium, usa un profilo dedicato e non espone porte di debug nell'installazione finale. Il pulsante Rete apre `nm-connection-editor` nella sessione grafica. I file precedenti modificati dall'installer vengono salvati con suffisso `.before-casa-control`.

La risoluzione 1280×800 viene riconosciuta dal display tramite EDID: non sono necessarie modifiche HDMI legacy a `config.txt`. Il touch usa il driver USB del sistema. Lo standby dell'app oscura la pagina e intercetta il primo tap; non è uno spegnimento fisico della retroilluminazione.

Fuori dalla rete domestica il catalogo resta navigabile e gli stati non disponibili non vengono simulati. Il collaudo con luci, valvole e misuratori va eseguito sulla LAN di casa. Prima di scollegare l'alimentazione spegnere Raspberry Pi OS dal sistema o con `sudo poweroff`.

Il backend controlla la rete ogni 15 secondi: una connessione Wi-Fi tardiva o un cambio di indirizzo/gateway riavvia la discovery e il controller Matter. Le conferme del vecchio collegamento vengono invalidate; i comandi non vengono ripetuti. Per Tado occorrono anche un indirizzo IPv6 della LAN e le rotte annunciate dai border router Thread: il solo indirizzo IPv4 non basta. Gli annunci Sonoff già memorizzati non rinnovano indefinitamente lo stato visualizzato.

Su questa rete domestica, dopo un riavvio il Raspberry riceve le rotte Thread ma può non ricevere subito il prefisso IPv6 della LAN. Il servizio seguente sollecita i normali annunci del router quando `wlan0` è connessa senza un indirizzo IPv6 globale; non imposta indirizzi statici. Un timer verifica questa condizione dopo 25 secondi dall'avvio e poi ogni 30 secondi. Se IPv6 è già disponibile non invia richieste. Il servizio è gestito da root, con sola capability `CAP_NET_RAW`; il backend mantiene `NoNewPrivileges=yes`:

```bash
sudo apt-get install --no-install-recommends ndisc6
sudo install -d -o root -g root -m 755 /usr/local/lib/casa-control
sudo install -o root -g root -m 644 casa_control/deploy/network_ipv6.sh /usr/local/lib/casa-control/network-ipv6.sh
sudo install -o root -g root -m 644 casa_control/deploy/casa-control-ipv6.service casa_control/deploy/casa-control-ipv6.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now casa-control-ipv6.timer
```

La richiesta dura al massimo sei secondi. Verifica: `systemctl status casa-control-ipv6.timer casa-control-ipv6.service`. Per disattivarla: `sudo systemctl disable --now casa-control-ipv6.timer`.
