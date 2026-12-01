# Casa Control · Cornice quadro V2

**Proposta meccanica parametrica, non ancora provata sull'hardware reale.** Modelli esportati, mesh chiuse e slicing Bambu Studio verificato. Il Raspberry è già fissato al retro del display con quattro viti, come confermato dall’utente: questo montaggio viene conservato. L’utente ha misurato il vetro (239 × 147 mm) e la profondità totale del gruppo montato dal vetro al punto più sporgente (30 mm). La prova fisica di incastro e il vano alimentatore restano da confermare. Iniziare dai due provini STL, separandoli dal resto del piatto nel proprio progetto di stampa.

## Aspetto e dimensioni

Cornice nera opaca, rettangolare, con bordo largo e spessore da quadro profondo. Fronte senza viti, display leggermente arretrato, ventilazione sulle superfici superiore/inferiore. Fondo asportabile dopo aver sfilato il quadro dalle due viti a parete.

| Voce | Quota |
|---|---:|
| Ingombro cornice | **300 × 210 × 56 mm** |
| Distacco indicativo dalla parete | 5 mm, con quattro tamponi EVA/EPDM |
| Sporgenza complessiva indicativa | 61 mm |
| Vetro Waveshare nominale | 239 × 147 mm, angoli R2 |
| Sede di centraggio | 239,8 × 147,8 mm |
| Apertura visibile nel fronte | 234 × 142 mm |
| Larghezza del bordo visibile | 33 mm ai lati; 34 mm sopra/sotto |
| Fondo stampato | 293,2 × 203,2 mm; piastra 4 mm |
| Asole di sospensione | Interasse **222 mm**; abbassamento **14 mm** |
| Foro ingresso testa / collo asola | Ø9,5 / 4,5 mm |
| Centri viti a quadro appeso | 39 mm dai lati; 38 mm sotto il bordo superiore |
| Apertura posteriore verso presa | 92 × 70 mm, centro 80 mm a sinistra nella vista da dietro |

Quote display dal [disegno ufficiale Waveshare](https://files.waveshare.com/wiki/10.1DP-CAPLCD/10.1DP-CAPLCD/10_1dp-caplcd.pdf). La finestra del fronte lascia visibile l'area attiva di 217,18 × 135,96 mm indicata nel disegno. La revisione del dispositivo fotografato va comunque confrontata con le quote nominali.

## File

- **Casa-Control-Cornice-H2D-v2.3mf**: progetto Bambu Studio con due piatti, sei oggetti, due traverse già presenti e due provini. Geometrie in millimetri, non scalare per farle entrare sul piatto.
- **stl/body.stl**: corpo unico della cornice, quantità 1.
- **stl/back.stl**: fondo senza supporti Raspberry, con asole, quantità 1.
- **stl/rail.stl**: traversa fermadisplay, quantità **2**.
- **stl/fit_coupon.stl**: provino 40 × 36 mm di angolo/sede e inserto M3.
- **stl/keyhole_coupon.stl**: provino asola, 36 × 42 mm.
- **cornice.scad**: sorgente OpenSCAD modificabile; selettore `part` e quote all'inizio.
- **dima-viti-222mm.svg**: dima su foglio 250 × 60 mm, da stampare in orizzontale al **100%**, senza adattamento. Controllare il riferimento da 50 mm con un righello.
- **preview/**: viste ricavate dal CAD. Le schede elettroniche nel render sono ingombri indicativi, non modelli meccanici certificati. La schermata del pannello proviene dal collaudo effettuato in ufficio.

## Stampa H2D

La H2D offre **325 × 320 × 325 mm a singolo ugello** e 300 × 320 × 325 mm nel volume condiviso a due ugelli. Non bisogna trattare i 350 mm complessivi come larghezza disponibile a un solo ugello. [Specifiche Bambu Lab](https://cdn1.bambulab.com/documentation/h2d/en/H2D_Laser_Full_Combo_20250305.pdf)

Il 3MF usa ugelli **standard da 0,4 mm**, un solo filamento, PETG nero, piatto PEI testurizzato, layer 0,20 mm, 5 pareti, 6 strati superiori/inferiori, gyroid 20%, brim esterno 8 mm e supporti disabilitati. Corpo e traverse sono orientati di 90° sul primo piatto; il fondo è sul secondo. Il fondo è stato spostato per lasciare il margine del brim nell'area del primo ugello. Il distacco fra alcuni brim può annullarsi: vanno rimossi dopo la stampa.

**Prima dello slicing finale sincronizzare il proprio profilo H2D e la reale configurazione degli ugelli/AMS, quindi scegliere il preset della bobina utilizzata.** Il progetto dichiara due ugelli standard, ma questo non verifica cosa sia montato sulla stampante. Temperatura PETG di partenza dal profilo Generic PETG H2D: 255 °C; impostazioni da adattare alla bobina. Non inviare direttamente i G-code del collaudo: non sono inclusi nella consegna.

Stime del solo slicing locale V2: circa **0.55 kg** di PETG e **17.9 ore complessive** per entrambi i piatti, provini compresi. Sono stime, non tempi misurati sulla stampante. Il corpo va stampato **con il fronte sul piatto**; il fondo con il lato parete sul piatto. Nessuna giunzione incollata sul perimetro del fronte. ASA nero è un'alternativa per maggiore resistenza termica, con il suo preset dedicato e tenendo conto del ritiro su un pezzo così grande. Il progetto fornito è impostato per PETG.

## Fissaggio del display

1. Applicare una guarnizione morbida sul ripiano del fronte, senza coprire lo schermo: EVA/silicone circa 2–3 mm di larghezza e 0,8 mm di spessore da verificare.
2. Inserire il display dal retro nella sede. Non forzare la misura e non premere sul pannello LCD.
3. Le due traverse si avvitano a quattro torrette M3 del corpo, a y ±68 mm. La quota delle torrette costituisce il fine corsa meccanico.
4. Posizionare quattro piccoli pattini morbidi, indicativamente EVA da 2 mm, sotto le traverse in corrispondenza del retro metallico ai lati, lontano dalla scheda. Spessore da verificare sul pezzo reale: devono trattenere senza flettere vetro o LCD.
5. Serrare leggermente contro le torrette. Il display resta smontabile. Non incollarlo e non usare la pressione delle viti per compensare quote sbagliate.

## Raspberry e cablaggi

Il Raspberry rimane **fissato al display sulle quattro viti già presenti**. Display e Pi vengono inseriti come gruppo unico; non servono le torrette stampate, le viti o i fori per il Pi sul fondo della V1. La posizione del Raspberry sul display e i suoi distanziali non vengono modificati. Le traverse devono appoggiare solo sulle zone libere del retro del pannello, senza interferire con scheda, supporto o cavi.

La misura comunicata dall’utente è **30 mm dal vetro frontale al punto più sporgente del gruppo assemblato**. Il vetro è stato confermato a **239 × 147 mm**. Nella geometria attuale il vetro appoggia a circa 4,8 mm dal fronte: il gruppo arriva quindi a circa 34,8 mm. La superficie interna del fondo è a 52 mm dal fronte, oppure 50 mm in corrispondenza dei rinforzi delle asole. Il margine geometrico stimato è pertanto **15,2–17,2 mm**; non è un collaudo termico o una prova fisica dell’incastro.

Manteniamo l’ingombro esterno a **56 mm** finché non è stato scelto e misurato l’alimentatore. Controllare che la misura di 30 mm includa i connettori inseriti e il reale passaggio dei cavi e che il fondo non ostacoli la ventola. Le quattro viti che già fissano il Pi al display rimangono in uso.

La finestra verso la presa rimane sul lato sinistro nella vista da dietro: va controllato che alimentatore/spina non occupino lo stesso spazio del Raspberry già montato. La posizione definitiva dipende dall’ingombro reale di entrambe le parti.

Servono cavi flessibili corti: micro-HDMI → HDMI, USB-A → USB-C dati per Touch, USB-C di alimentazione per il Pi. Valutare connettori angolati compatibili con il verso reale delle porte. Deve rimanere margine per curvare i cavi, usare il pulsante di accensione e sfilare la microSD quando il quadro è smontato. Le coppie di piccoli fori sul fondo accettano fascette di fermacavo solo se rimangono libere rispetto al gruppo montato. Non lasciare che la trazione del cavo gravi sulle porte.

## Materiale di montaggio indicativo

| Quantità | Componente |
|---:|---|
| 8 | Inserti termici M3 corti, lunghezza circa 4 mm; foro CAD Ø4,2 mm da validare con il provino e la scheda del proprio inserto |
| 4 | Viti M3 × 8 a testa cilindrica per le traverse, con rondelle |
| 4 | Viti M3 × 8 svasate per il fondo |
| 4 | Pattini morbidi per le traverse |
| 1 | Guarnizione morbida sottile per il ripiano del vetro |
| 4 | Tamponi EVA/EPDM posteriori, circa 15 × 15 × 5 mm |
| 2 | Viti parete con gambo circa Ø4 mm e testa 7,5–8,5 mm, più tasselli adatti alla parete |

Verificare le lunghezze delle viti prima di serrare: nessuna deve andare a fondo contro vetro, PCB o materiale chiuso. L'inserto M3 e il suo foro di stampa non sono universali.

## Come si appende

Le asole hanno l'ingresso tondo **in basso** e il collo stretto **verso l'alto**. Avvicinare il quadro alla parete facendo entrare le due teste nei fori tondi e abbassarlo di circa 14 mm. Le teste vengono trattenute dietro i colli stretti. Nessun foro appare sul davanti.

La piastra è rinforzata a 6 mm intorno alle asole. Con i tamponi posteriori da 5 mm, partire da una distanza sotto la testa della vite di circa **11–12 mm dalla parete**, da regolare con il provino per eliminare il gioco. I tamponi sostengono il retro e mantengono un passaggio d'aria. I quattro bulloni del fondo sono accessibili dopo aver sollevato il quadro dalla parete. Verificare che presa, alimentatore e cavi non impediscano i 14 mm di scorrimento. Prima di forare vicino alla scatola elettrica, individuare il percorso dei cavi nella parete.

## Alimentazione proposta per la presa già presente

**Alimentazione definitiva ancora da scegliere.** È stata valutata la richiesta di un unico alimentatore con due uscite USB-C: una con profilo 5–5,1 V / 5 A per il Pi e una 5 V / 2 A di riserva per il display, disponibili simultaneamente. Non è stato ancora selezionato un modello compatibile né dimensionato il suo fissaggio. La V2 non include un alloggiamento definitivo per questo alimentatore. Il solo ingombro del gruppo display/Pi non basta a confermare il vano della presa.

La proposta iniziale, alternativa da collaudare, era la seguente.

**Prima scelta: un alimentatore ufficiale Raspberry Pi 27 W completo e chiuso, inserito nella presa esistente dietro al quadro.** Il suo cavo USB-C entra dal passaggio posteriore e alimenta il Pi. L'eventuale parte sporgente del corpo dell'adattatore occupa il vano libero sul lato della presa, separato dal Pi. La finestra va riposizionata/allargata solo dopo aver misurato presa, spina e verso del cavo.

Il display può ricevere corrente e dati dal **solo cavo USB collegato alla porta Touch**, come descritto da Waveshare. Il consumo dichiarato è 4 W, circa 0,8 A tipici; il massimo non è specificato. Con un alimentatore PD che negozia 5 A, il Pi 5 porta il budget totale USB a 1,6 A. Quindi **un unico alimentatore è una soluzione plausibile da collaudare**, non ancora confermata su questo insieme. Fare la prova a massima luminosità, con carico sul Pi e con l'audio se previsto. Tenere conto delle altre periferiche USB; non usare un alimentatore USB-C generico che dichiari soltanto una potenza elevata a 9/12/20 V.

Se la prova mostra instabilità o manca margine USB, resta la soluzione a **due adattatori completi**: quello ufficiale per il Pi e un 5 V 2 A per la porta Power del display, come alimentazione esterna prevista dal produttore. In tal caso serve spazio/presa adeguato da misurare e non basta assumere che tutto entri nella V2.

La V2 non è progettata come involucro per morsetti o moduli aperti a 230 V. Se nella scatola ci sono solo conduttori, un elettricista deve predisporre una presa o una soluzione chiusa idonea. La resistenza termica del filamento non rende la parte stampata un involucro elettrico certificato. Non è previsto il collegamento diretto di una generica uscita 5 V a un connettore USB-C senza verificare negoziazione e protezioni.

Fonti: [Waveshare, collegamento Touch e alimentazione](https://www.waveshare.com/wiki/10.1DP-CAPLCD), [Raspberry Pi, alimentatore 27 W e budget USB](https://pip-assets.raspberrypi.com/categories/898-raspberry-pi-27w-usb-c-power-supply/documents/RP-008245-DS-1-27w-usb-c-power-supply-product-brief), [disegno Pi 5](https://pip-assets.raspberrypi.com/categories/892-raspberry-pi-5/documents/RP-008347-DS-1-raspberry-pi-5-mechanical-drawing.pdf).

## Controlli prima di stampare e chiudere

Vetro e profondità comunicati dall’utente: 239 × 147 mm e 30 mm. Confermare la revisione del pannello, il passaggio effettivo dei cavi, la lunghezza reale degli inserti, sporgenza dei connettori e dimensioni della presa/adattatore. Provare gli incastri e le asole su piccoli pezzi. Dopo il montaggio eseguire un collaudo termico a cornice chiusa con luminosità massima e carico sul Pi; controllare temperatura, eventuale throttling e stabilità del display. Non c'è ancora una verifica strutturale o termica sul pezzo stampato.
