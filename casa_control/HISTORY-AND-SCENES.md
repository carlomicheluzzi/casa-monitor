# Storico energetico e scenari · Casa Control 0.3.0

## Consumi mensili

Aprire **Energia → Storico e confronti**. Selezionare anno, mese oppure tutti i dodici mesi, zona 1, zona 2 o tutta la casa, e l'anno di confronto. Toccare una barra seleziona il mese; **Esporta CSV** scarica i valori e la qualità dei due periodi selezionati, utilizzabili per il confronto con la bolletta.

I consumi derivano dalle differenze dei contatori dei quattro canali Shelly EM, separatamente. La documentazione Shelly definisce `total` in Wh; Casa Control lo converte in kWh. Non si integrano i campioni istantanei in watt per inventare i consumi storici. [API Shelly EM](https://shelly-api-docs.shelly.cloud/gen1/#shelly-em-emeter-index).

- Zona 1: soggiorno, cucina, bagno Carlo e ingresso; somma dei canali Forza 1 e Luce 1.
- Zona 2: camera grande, camera piccola, bagno Gloria e corridoio; somma di Forza 2 e Luce 2.
- Tutta la casa: somma dei quattro canali, senza aggiungere una seconda volta prese o singoli elettrodomestici.

L'archivio parte dall'installazione della nuova versione. I valori cumulativi iniziali servono da riferimento, non diventano consumi del mese. I mesi senza dati mostrano **—**, mentre un intervallo osservato senza consumo può correttamente mostrare zero. La copertura indica quanta parte del mese è supportata dagli intervalli dei contatori attesi, non la percentuale di tempo in cui la pagina è aperta.

Le osservazioni vengono conservate circa una volta al minuto per canale, insieme agli aggregati mensili, senza scadenza annuale. Restano nello stesso `history.sqlite` privato, in nuove tabelle: `energy_readings_v1`, `energy_months_v1`, `energy_gaps_v1`. La vecchia tabella `energy` conserva l'andamento recente della potenza e mantiene il limite di sette giorni; le nuove tabelle non vengono cancellate da quella manutenzione. La pagina non deve restare aperta: raccoglie il backend finché il Raspberry rimane acceso e collegato ai misuratori.

Il calendario è **Europe/Rome**, con gestione di ora legale e anni bisestili. Le interruzioni della rete all'interno di un mese possono essere recuperate dalla differenza del contatore alla riconnessione, se resta coerente. Diminuzioni del contatore, riavvii del misuratore e incrementi implausibili vengono segnalati senza aggiungere una quantità inventata.

Un intervallo che attraversa il confine tra due mesi viene conservato come incerto e non ripartito arbitrariamente tra i mesi. Perciò anche un mese quasi interamente osservato può risultare parziale: il totale mostrato è quello attribuito con certezza, con copertura e intervalli incerti visibili. Non è un sistema fiscale di misura né una riconciliazione automatica delle fasce della bolletta. Non recupera automaticamente gli archivi precedenti memorizzati negli Shelly o nel cloud. Il database deve essere incluso nei backup privati del Raspberry.

## Scenari dalla Home

Il pulsante **Scenari** apre un'area dedicata, con:

- **Esco di casa:** scegliere spegnimento luci, antigelo Tado e, facoltativamente, discesa delle tapparelle. Le prime due scelte sono preselezionate; le tapparelle richiedono una scelta esplicita.
- **Rientro a casa:** ripristinare luci e impostazioni Tado salvate, oppure aggiungere la salita delle tapparelle.
- Comandi separati per accendere/spegnere tutte le luci, impostare antigelo, ripristinare il riscaldamento e avviare salita/discesa delle tapparelle.
- **Ferma tutte le tapparelle:** disponibile anche durante uno scenario; interrompe i comandi ancora in coda e richiede Stop alle tapparelle configurate.

Prima dell'esecuzione vengono elencati dispositivi, stanze e azioni. La conferma è valida per 90 secondi; un doppio tocco sulla stessa conferma non crea un secondo lavoro. Lo scenario prosegue sul backend anche cambiando pagina. Esiti confermati, saltati e non confermati rimangono distinti e consultabili. Dispositivi non raggiungibili non vengono dichiarati comandati; scritture ambigue non vengono ripetute automaticamente.

Le luci comprendono i punti luce BTicino e Sonoff classificati come luce/dimmer. Sono escluse le prese, i misuratori e i carichi non associati. I due boiler previsti (bagno Carlo e bagno Gloria) sono visibili come **Da configurare**: non vengono comandati senza associazione certa dei relè Shelly 1PM e collaudo.

L'antigelo applica un setpoint manuale di **5 °C** e la modalità riscaldamento ai sei attuatori Tado e al sensore termostato del soggiorno, se disponibili. Non disalimenta i dispositivi né promette di sospendere indefinitamente le programmazioni Tado. La durata delle modifiche manuali e la programmazione restano gestite da Tado. La protezione antigelo Tado corrisponde a 5 °C, ma questa implementazione usa un setpoint esplicito, non un comando cloud Away. [Documentazione Tado](https://help.tado.com/it/articles/9229568-come-configuro-la-programmazione-intelligente-nella-mia-tado-x-home).

Prima delle modifiche si salvano temperature, modalità e stati luce in `scene-memory.json`. **Ripristina** recupera questi valori, non una temperatura generica di 20/21 °C e non una programmazione cloud. Se dopo lo scenario un dispositivo è stato modificato dall'app, da una programmazione o manualmente, il ripristino lo salta e segnala il conflitto: la scelta più recente viene conservata. Richiedere nuovamente antigelo senza altre modifiche non perde il setpoint originario.

I comandi globali delle tapparelle indicano una direzione assoluta: **Alza tutte** non ferma una tapparella già in salita. Nei controlli individuali resta il comportamento richiesto: ripremere Alza/Abbassa ferma. Interblocco, conferma OFF prima delle inversioni e limite di 90 secondi rimangono applicati. La posizione finale non è misurata: viene confermato il comando di direzione, non la chiusura/apertura completa.

Durante uno scenario sono bloccati nuovi comandi manuali concorrenti, tranne Stop; l'updater rinvia l'installazione. Dopo un riavvio uno scenario incompleto è marcato da verificare e non viene ripreso automaticamente. Le nuove tabelle e i file aggiuntivi non sostituiscono le chiavi Matter/HomeKit/Sonoff.

## Verifica

Test automatici con database temporanei e trasporti simulati: contatori, reset, intervalli a cavallo dei mesi, riavvii, persistenza, zone, confronto anni, CSV, ora legale, doppia conferma, salvataggio/ripristino, conflitti, dati scaduti e direzioni idempotenti delle tapparelle. Il collaudo browser usa solo provider finti. Il test delle macro sulla casa reale e l'associazione dei boiler vanno eseguiti a casa, dopo l'attivazione iniziale dell'updater.
