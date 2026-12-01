# Casa Control · Cornice V3 · H2D

Modello stampabile con **bordo frontale uniforme**, alimentatore commerciale chiuso e presa volante su vassoio regolabile. Le geometrie sono verificate al computer; incastro, presa acquistata e temperature devono essere collaudati sul montaggio reale. Le schede, l’Anker e la presa nelle anteprime sono ingombri illustrativi, esclusi dagli STL.

## Quote finali

| Voce | Millimetri |
|---|---:|
| Cornice esterna | **300 × 219 × 106** |
| Bordo stampato, tutti e quattro i lati | **39** |
| Apertura sullo schermo | 222 × 141 |
| Vetro comunicato dall’utente | 239 × 147 |
| Sede vetro, con gioco 0,4 per lato | 239,8 × 147,8 |
| Gruppo display/Raspberry, dal vetro al punto posteriore | 30, misura utente |
| Fondo, piastra / ingombro con supporti | 4 / 55 |
| Vassoio rimovibile | 212 × 50 × 3 |
| Ingombro massimo previsto presa + caricatore + connettori | **180 × 46 × 44** |
| Apertura posteriore verso presa a parete | 150 × 95, centrata |
| Distacco dalla parete con tamponi | 5 |
| Sporgenza complessiva indicativa | 111 |

L’apertura lascia circa 2–2,5 mm di margine intorno all’area attiva nominale Waveshare. Il vetro non viene tagliato: il suo margine passa dietro al fronte. Con il vetro a circa 4,8 mm dal davanti, il gruppo misurato arriva a circa 34,8 mm. Il vassoio comincia a 48 mm: **13,2 mm di spazio geometrico** dietro il punto più sporgente. Considerare anche le curve reali dei cavi e la ventola. Il vano posteriore mantiene il bordo del fronte uniforme senza aumentare quello inferiore.

## Alimentazione con l’Anker indicato

Il link Amazon B0BDKSW8GC identifica l’**Anker 523 Nano 3, 47 W, A2039**, con due USB-C. Il manuale dichiara **5 V / 3 A**, mentre i 47 W complessivi e la ripartizione 27 + 20 W comprendono profili a tensione superiore. Il Pi usa 5 V: questo caricatore **non sostituisce un 5,1 V / 5 A a pieno margine**. Raspberry Pi documenta l’uso di una sorgente 5 V / 3 A con il limite USB di 600 mA, condiviso con la ventola. Non forzare i limiti di corrente per nascondere eventuali avvisi.

Collegamenti previsti:

1. Presa esistente a parete → **prolunga completa con spina a basso profilo e presa femmina chiusa**, compatibile con la spina europea dell’Anker.
2. Presa femmina → Anker, fissati separatamente al vassoio.
3. USB-C 1 → ingresso USB-C del Raspberry, con cavo corto di buona qualità da 3 A.
4. USB-C 2 → porta **Power** del Waveshare, a 5 V. Il display dichiara 4 W tipici; prevedere almeno 1 A, con margine per luminosità/audio.
5. USB-A Raspberry → porta **Touch** del display, con cavo dati USB-C; micro-HDMI Raspberry → HDMI del display.

Il vassoio accoglie componenti già isolati e chiusi. **Non è un involucro per morsetti o alimentatori aperti a 230 V.** Scegliere una presa compatta entro l’ingombro indicato: una grossa femmina Schuko può superare 46 × 44 mm. Misurare l’insieme acquistato con spine e USB-C inseriti prima della stampa lunga. La posizione sul vassoio è regolabile; l’ingombro massimo del vano resta quello indicato.

L’Anker va prima provato sul banco con entrambe le uscite collegate, luminosità massima e carico reale del pannello. Verificare assenza di sottotensione e sfarfallio. Il suo manuale indica temperatura ambiente consigliata **0–25 °C** e possibile riduzione di potenza fra 26 e 35 °C ad alto carico: occorre misurare anche l’aria intorno al caricatore a cornice chiusa. La ventilazione del CAD non costituisce un collaudo termico. Se manca margine, rivalutare l’alimentazione prima di chiudere il case; la soluzione 5 A ufficiale richiede una diversa organizzazione delle due alimentazioni.

Fonti: [Anker, prodotto A2039](https://www.anker.com/eu-en/products/a2039-nano-47w-charger), [manuale Anker](https://lp.ankerjapan.com/hubfs/aoos/manual/A2039Manual.pdf), [Raspberry Pi, alimentazione e corrente USB](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply), [Waveshare, display e Power/Touch](https://www.waveshare.com/wiki/10.1DP-CAPLCD), [disegno Waveshare](https://files.waveshare.com/wiki/10.1DP-CAPLCD/10.1DP-CAPLCD/10_1dp-caplcd.pdf).

## Montaggio

- Conservare il Raspberry sulle **quattro viti già presenti sul display**.
- Applicare sul ripiano del vetro una guarnizione morbida indicativamente da 0,8 mm, senza coprire lo schermo. Inserire il gruppo dal retro.
- Avvitare le due traverse alle quattro torrette del corpo. Interporre pattini EVA morbidi, indicativamente da 2 mm, sulle zone metalliche libere del pannello. Le viti arrivano a battuta sulle torrette: non usare il serraggio per flettere vetro o schede.
- Montare il vassoio sulle quattro colonne del fondo con viti svasate a filo, testa verso il display. Disporre caricatore e presa con le loro superfici poggiate su piccoli pattini isolanti da circa 2 mm; usare due fascette a strappo da 10–12 mm nelle asole per trattenerli separatamente. Le uscite USB restano accessibili.
- Guidare i cavi lontano da ventola e bordi. La presa commerciale deve mantenere il proprio fermacavo. Lasciare un’ansa per lo scorrimento sulle asole e lo smontaggio.
- Chiudere il fondo con quattro viti svasate. Per aprirlo, sfilare il quadro e **scollegare la prolunga dalla presa a parete prima di svitare il fondo**.

Materiale indicativo: **12 inserti M3 corti da circa 4 mm**, 4 viti M3 × 8 a testa cilindrica per le traverse, 8 M3 × 8 svasate (fondo e vassoio), 4 rondelle, guarnizione, pattini, due fascette e quattro tamponi posteriori da 5 mm. I fori degli inserti sono Ø4,2 × 5,5 mm: provarli con il proprio inserto. Controllare le lunghezze delle viti sul pezzo reale.

## Ventilazione e sospensione

Due file di fessure **sotto e sopra** la cornice, più la griglia posteriore. Le aperture laterali al percorso dell’aria non vanno coperte da cavi o componenti. Il quadro va montato in orizzontale, lasciando liberi ingresso inferiore e uscita superiore.

Due asole posteriori rinforzate a 6 mm, **interasse 222 mm**. Centri delle viti a quadro appeso: 39 mm dai lati e 38 mm sotto il bordo superiore. Ingresso testa Ø9,5 mm, collo 4,5 mm; abbassamento 14 mm. La dima SVG va stampata al 100%, verificando il tratto da 50 mm. Con tamponi posteriori da 5 mm, partire da circa 11–12 mm sotto la testa della vite e regolare col provino. Scegliere viti e tasselli per la parete e per il peso effettivo del montaggio. Verificare il percorso dei cavi nella parete prima di forare vicino alla presa.

## Stampa H2D e file

Il progetto usa **un solo ugello standard da 0,4 mm**, PETG nero, piatto PEI testurizzato, layer 0,20 mm, 5 pareti, 6 strati superiori/inferiori, gyroid 20%, brim esterno 8 mm e nessun supporto. Volume controllato a singolo ugello: **325 × 320 × 325 mm**, anziché assumere 350 mm disponibili a un ugello. Sincronizzare il proprio profilo H2D/ugelli/AMS e risliciare con la bobina effettiva.

- `Casa-Control-Cornice-H2D-v3.3mf`: due piatti, sette oggetti. Piatto 1: corpo e due traverse. Piatto 2: fondo, vassoio e due provini. I provini stanno nell’apertura del fondo senza sovrapporsi alla sua geometria.
- `stl/body.stl`: corpo, fronte sul piatto, quantità 1.
- `stl/back.stl`: fondo con colonne, lato parete sul piatto, quantità 1.
- `stl/rail.stl`: traversa, quantità **2**.
- `stl/power_tray.stl`: vassoio, lato svasature sul piatto, quantità 1.
- `stl/fit_coupon.stl` e `stl/keyhole_coupon.stl`: prove economiche prima dei pezzi grandi. Nel 3MF disabilitare temporaneamente gli altri oggetti per stampare solo i provini.
- `cornice.scad`: CAD parametrico, tutte le quote in millimetri.
- `build_project.py`: verifiche delle mesh e costruzione di un input 3MF con profilo Bambu esistente; richiede Python e numpy. Per rigenerarlo usare `--template Casa-Control-Cornice-H2D-v3.3mf --output input.3mf` e poi esportare/risliciare in Bambu Studio.
- `preview/`: viste ricavate dal CAD; `validation.json`: verifiche e stime dello slicing.

**Nessun G-code è incluso.** Stime effettive e risultato dello slicing sono in `validation.json`. Il modello non è stato ancora provato con l’alimentatore, la presa e l’hardware fisici; il supporto regolabile riduce la dipendenza dalla forma dei componenti, senza sostituire la verifica delle quote.

Stima locale del progetto completo: **792,5 g di PETG e 28,2 ore**, provini inclusi. È una previsione di Bambu Studio, non un tempo misurato sulla stampante. `quote-fronte.svg` documenta i quattro bordi da 39 mm; `schema-alimentazione.svg` riassume i collegamenti con componenti chiusi.
