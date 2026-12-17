# 🌶️ Pepper Farm

App per **Home Assistant** che gestisce i peperoncini dal seme al raccolto:

- **Serra interna** (da gennaio): tappetini riscaldanti, lampada, umidificatore, riscaldatore dell'aria e controllo di aria, umidità e VPD, con profili diversi per ogni stadio.
- **Giardino** (dalla bella stagione): irrigazione a goccia con valvola, che decide se annaffiare guardando pioggia, previsioni, umidità del terreno e gelo.
- **Piante e calendario**: gruppi di piante con specie, data di semina, stadio e vaso; promemoria per germinazione, prevenzione del marciume (olio di neem), tappetino da togliere dopo la nascita, piantine che filano, rinvaso, indurimento, trapianto e raccolto.
- **Semina**: ammollo in camomilla con conto alla rovescia (avviso a 48 ore e dopo 72) e mappa dei bicchierini sui tappetini (ogni fila col suo numero di bicchierini, come le mensole di uno scaffale) più una vista della tenda dall'alto, così sai sempre quale varietà c'è in ogni bicchierino, anche se sono tutti uguali.
- **Concimazione**: promemoria settimanali per le piante in vaso (più rari per quelle in terra), con il tocco «Concimato oggi» per segnare l'ultima volta.
- **Vaso e indurimento**: il vaso consigliato per stadio e specie, con avviso se quello in uso è troppo piccolo; la regola dei 4 giorni d'ombra per abituare le piantine al sole.
- **Consulente Gemini** (piano gratuito): risponde alle domande conoscendo le tue piante e le misure della serra, anche da una foto.
- **Grafici della serra**: temperatura, umidità e VPD delle ultime 24 ore o dei 7 giorni, con la fascia giusta per lo stadio e le strisce di quando lampada, tappetini, umidificatore e riscaldatore erano accesi.
- **Raccolto e rese**: registri pezzi e peso di ogni raccolto e vedi totali, rese per varietà e grammi per pianta.
- **Foto delle piante**: un diario fotografico per ogni gruppo, con analisi facoltativa di Gemini che confronta anche con la foto precedente.
- **Fotovoltaico**: quando c'è energia che avanza, la serra si scalda un po' di più (sempre sotto i limiti di sicurezza).
- **Etichette QR**: stampi un QR per ogni gruppo di piante; inquadrandolo col telefono si apre quel gruppo con le azioni rapide.
- **Archivio semi**: le bustine con anno, quantità, provenienza e piccantezza (SHU), con l'avviso sui semi vecchi; l'ammollo e la semina scalano i semi usati.

I valori di partenza vengono dalle guide di coltivazione di Semi Strani (Carlo Martini): temperature, umidità, concimazione, vaso e indurimento. Sono tutti modificabili.

Si usa da un pannello nella barra laterale di Home Assistant (stile "vetro blu", come la dashboard Home) e da una scheda per la dashboard che riassume tutto e, con un tocco, apre il pannello.

---

## Installazione

1. Crea il repository GitHub e installa l'app da Marketplace, come per le altre app (Desco, Scove, Tapon).
   In alternativa, a mano: copia la cartella `custom_components/pepper_farm` in `config/custom_components/` e riavvia Home Assistant.
2. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Pepper Farm**.
3. Segui i 4 passaggi: entità della serra, entità del giardino, servizi di notifica, chiave Gemini. Tutto è facoltativo: puoi iniziare con la sola serra e aggiungere il resto dopo da **Configura**.
4. Apri **Pepper Farm** dalla barra laterale e aggiungi il primo gruppo di semi.

Il numero di versione è quello classico `1.0.x` (non il codice del commit).

### Cosa ti serve in Home Assistant

| Funzione | Entità da indicare |
| --- | --- |
| Serra | `switch` lampada, `switch` tappetini, `switch` umidificatore, `switch` riscaldatore dell'aria, sensore temperatura aria, sensore umidità aria, sensore temperatura substrato (tutti facoltativi, ma senza non c'è controllo) |
| Serra (extra) | sensori di potenza di lampada, tappetini e riscaldatore (rilevano un relè incollato o un carico spento), umidità substrato, surplus del fotovoltaico |
| Giardino | `switch` valvola, sensore umidità terreno, temperatura esterna, pioggia 24 h, entità `weather` per le previsioni |
| Avvisi | uno o più servizi `notify.mobile_app_…` o il gruppo famiglia |
| Consulente | chiave API gratuita di Google AI Studio |

I file in `esphome/` sono due centraline pronte: `pepper-serra.yaml` (ESP32-S3, per esempio Freenove da 8 MB; per una ESP32 classica i pin alternativi sono nel file) e `pepper-irrigazione.yaml` (ESP32 classica, solo se hai un'elettrovalvola cablata: con una valvola Zigbee a batteria, per esempio Sonoff SWV, non serve). Creano proprio gli `switch` e i sensori che servono. Se l'umidificatore ha già una presa smart, collega quella a Pepper Farm e lascia stare il terzo relè. Il quarto relè è per il riscaldatore dell'aria (vedi sotto).

### Scheda per la dashboard

L'integrazione carica da sola la scheda `custom:pepper-farm-card`. Nell'editor della dashboard scegli **Aggiungi scheda → Pepper Farm**, oppure in YAML:

```yaml
type: custom:pepper-farm-card
title: Peperoncini      # facoltativo
compact: false          # true = una riga sola, comoda nei popup
```

Un tocco apre l'interfaccia completa (solo per gli amministratori; gli altri vedono il riepilogo). Per farla aprire da un elemento della dashboard Home, usa l'azione *Naviga* verso `/pepper-farm`.

---

## Come ragiona

**Serra.** Appena c'è almeno un gruppo di piante in germinazione, piantina o vegetativa, la serra si regola secondo lo stadio **più giovane** presente: temperatura del substrato, ore di luce, umidità e VPD ideali sono nella scheda *Serra*. I tappetini usano un termostato con isteresi, la lampada segue il fotoperiodo dall'orario di accensione.

In germinazione il substrato punta a **22–23 °C costanti** (22 per annuum e baccatum, 23 per chinense e frutescens, 20 per i rocoto, che vanno nell'angolo meno caldo): la guida avverte che da 28 °C i semi si rovinano, quindi il limite dei tappetini è 28 °C. Sotto la pellicola da cucina l'umidità resta intorno al 90%, ma solo nei bicchierini: l'aria della tenda non si regola su quel valore (limiti larghi, niente allarmi di aria secca e umidificatore fermo). La pellicola si alza dopo 4 giorni per una spruzzata d'acqua e si toglie ai semi nati. Se dopo 30 giorni non è spuntato niente, il promemoria dice di ripartire da capo con vasetto, terriccio e temperatura nuovi. Altri promemoria dalle guide: due giorni dopo la semina olio di neem al 2–4% contro il marciume del colletto (la guida dice che una piantina con il fusto molle va tolta subito), pochi giorni dopo la nascita i bicchierini vanno tolti dal tappetino (o con 3–4 cartoni sotto), e se le piantine filano più luce o rincalzo lasciando fuori 1 cm di fusto. L'ammollo in camomilla (48–72 ore, due bustine per tazza, soprattutto per i chinense) è facoltativo e lo conosce il consulente Gemini.

**Semina.** La pagina *Semina* parte dall'ammollo: segni varietà, numero di semi e ora di inizio, e a 48 ore ricevi la notifica «puoi seminare» (a 72 ore un secondo avviso). Poi crei una o più *vaschette*, cioè le file di bicchierini come le vedi dall'alto sul tappetino (file A, B, C…, colonne 1, 2, 3… da sinistra a destra guardando dalla porta): ogni fila può avere un numero diverso di bicchierini, e scegli se la fila A è la più vicina alla porta. Le vaschette si spostano a sinistra o a destra e la card «La tenda dall'alto» le mostra tutte insieme in miniatura. I bicchierini sono disegnati col colore della varietà e, quando nascono, spunta la piantina. Per seminare scegli l'ammollo (o «senza ammollo»), tocchi i bicchierini liberi e confermi: ogni bicchierino ricorda varietà, data e stato, e il gruppo di piante si crea da solo (o cresce, se hai già seminato la stessa varietà lo stesso giorno). Toccando un bicchierino occupato segni «è nato», «non è nato» (il numero di piante scende di uno) o lo liberi quando lo tolgi dal tappetino. Quando tutti i bicchierini di una varietà sono nati, compare il bottone per passare a *Piantina*. Se elimini il gruppo, i suoi bicchierini tornano liberi.

**Riscaldatore dell'aria.** I tappetini scaldano solo il terriccio: se la stanza è fredda (per esempio una tenda al piano terra non riscaldato, 10–12 °C) l'aria resta troppo fredda e dopo la nascita le piantine non crescono (la guida dice che sotto i 20 °C si fermano e sotto i 10 °C muoiono). Con un riscaldatore collegato, l'app tiene l'aria almeno a **24 °C in germinazione, 23 in piantina, 22 in crescita, 19 in indurimento** (si può fissare un valore tuo nelle impostazioni), con isteresi di 2 °C e una pausa minima di 3 minuti tra un'accensione e l'altra per non consumare il relè. Si spegne se l'aria supera 30 °C (e riparte solo quando torna sull'obiettivo), se il sensore dell'aria non si aggiorna da più di 10 minuti o se la serra è vuota. Il consiglio è un **termoventilatore ceramico PTC da 300–500 W con spina e manopola meccanica** (niente display o telecomando: dopo uno stacco di corrente resterebbe spento), possibilmente IPX4, collegato a una presa comandata dal quarto relè. La manopola va regolata più in alto dell'obiettivo: è il paracadute se il relè si incolla. Con la misura del consumo l'app avvisa anche se è acceso ma non assorbe, o spento ma assorbe (relè incollato). Questo riscaldatore consuma molto d'inverno: isola il fondo e i lati della tenda con pannelli.

**Umidificatore.** Punta all'umidità giusta per lo stadio (circa 65% per piantine e crescita, 55% in indurimento; in germinazione resta fermo, perché l'umidità serve solo sotto la pellicola dei bicchierini), con una fascia attorno all'obiettivo per non accendersi e spegnersi di continuo. Puoi fissare un obiettivo tuo nelle impostazioni della serra: nella pagina Serra tocchi la riga «Impostazioni serra» e si apre una finestra con tutti i campi.

**Concimazione.** Non dosa niente da sola: ti ricorda quando concimare e tu segni «Concimato oggi». In vaso si parte dalla quarta foglia (circa 21 giorni dopo la nascita) con 1 ml di fertilizzante bio per litro d'acqua una volta a settimana, e si sale piano fino alla dose in etichetta; foglie verde molto scuro = troppo, giallicce = poco. Per le piante in terra un ammendante (stallatico in pellet o NPK 3-3-3) ogni 30 giorni. Una scossa in più con un NPK 20-20-20 va bene al massimo 4–5 volte a stagione. I giorni sono tutti regolabili. Se non segni la concimazione, il promemoria si ripete ogni 3 giorni.

**Vaso.** Per ogni gruppo puoi indicare i litri del vaso (o «in terra»). Il pannello propone il vaso giusto per lo stadio (semenzaio, poi 7×7×10 cm con terriccio universale, pomice e perlite, poi 1–2 litri solo se serve) e per la specie definitiva: annuum 5–12 L, frutescens 10–15 L, baccatum 15–20 L, chinense 12–20 L (meglio 15 o più), pubescens 15–20 L. Sotto il minimo assoluto (7 L per chinense e baccatum, 5 L per gli altri) la pianta risulta «troppo piccola»; tra il minimo assoluto e quello consigliato «un po' stretta».

**Indurimento.** Nello stadio *Indurimento* il pannello ti dice la fase del giorno: 4 giorni di ombra totale, 4 di sole filtrato, qualche giorno di sole solo la mattina, poi sole pieno. La sera le piante rientrano se la minima scende sotto 18–20 °C.

**Acqua e pH.** Il terriccio sta bene con pH 6–6,5. L'acqua del rubinetto lo alza col tempo: meglio acqua piovana o distillata, soprattutto per i semenzai. Con acqua dura si può abbassare il pH con 2 ml di aceto bianco per litro (2,5–3 ml se l'acqua è molto basica, oltre 8). Pepper Farm non misura il pH: è un consiglio, e Gemini lo conosce.

**Rinvaso.** Al primo rinvaso si tolgono i cotiledoni e le foglie gialle o malformate (il «trimming»), si usa terriccio nuovo e un poco di concime bio con radicante.

**Fine stagione e svernamento.** Il 1° agosto le piante in vaso ricevono il promemoria per ferro e potassio (per esempio Sequestrene) ogni 2 settimane fino a fine settembre: allungano la vita delle piante di 2–3 mesi. A metà ottobre arriva il promemoria per lo svernamento: potatura decisa, in casa vicino a una finestra luminosa, pochissima acqua e niente concime. Sotto 8–10 °C per più giorni le piante muoiono; i rocoto resistono quasi fino a 0 °C. Chinense, baccatum, frutescens e pubescens vivono oltre 5 anni, gli annuum 2–3.

**Annaffiatura.** Sempre alla base del fusto, mai sulle foglie; tra una annaffiatura e l'altra il terriccio deve asciugarsi per un giorno o due, soprattutto per i super hot. Sotto i 20 °C le piante non crescono e sotto i 10 °C muoiono: per questo l'allarme freddo scatta con minime previste sotto i 10 °C.

**Giardino.** Quando c'è un gruppo in stadio *In giardino* o *Fruttificazione*, la valvola si apre agli orari impostati e per la durata impostata, salvo:

- pioggia caduta nelle ultime 24 h o prevista nelle prossime ore;
- terreno già umido;
- rischio di gelo;
- giorni non in programma.

Se il terreno è molto secco irriga comunque. Se fa molto caldo aggiunge un ciclo extra la sera. Ogni decisione resta nello storico.

**Fotovoltaico.** Se indichi un sensore con la potenza che avanza (per esempio quella immessa in rete), quando supera la soglia (500 W di partenza) gli obiettivi di tappetini e riscaldatore salgono di 1–1,5 °C: è calore "gratis" accumulato nel substrato. Il boost si spegne quando il surplus scende sotto il 60% della soglia, e non supera mai i limiti di sicurezza (massimo del substrato, massimo dell'aria, massimo dello stadio). Se il sensore dà valori negativi quando immetti, spunta *Il sensore è negativo quando immetto in rete* nelle impostazioni della serra. Con le batterie di accumulo la potenza immessa in rete compare di solito solo quando sono piene: scegli il sensore che ti dice davvero quanta energia avanza.

**Grafici.** Un punto ogni 5 minuti, conservati 8 giorni (non servono sensori in più: Pepper Farm legge quelli che hai già indicato). La fascia verde è l'intervallo giusto per lo stadio più giovane presente.

**Foto.** Le foto stanno nella cartella `pepper_farm_photos` di Home Assistant (una versione grande al massimo 1280 pixel e una miniatura), fino a 60 per gruppo. Con l'analisi attiva la foto viene mandata a Gemini insieme alle misure della serra; l'analisi è un consiglio, non una diagnosi. Eliminando un gruppo si eliminano anche le sue foto.

**Etichette QR.** Il codice contiene l'indirizzo con cui apri Home Assistant (per esempio `http://homeassistant.local:8123/pepper-farm?g=…`): puoi cambiarlo nella finestra dell'etichetta, così funziona anche dal telefono. Il telefono deve poter raggiungere quell'indirizzo, e se non hai già fatto l'accesso Home Assistant te lo chiede prima di aprire il gruppo. Il pannello è solo per gli amministratori.

**Archivio semi.** I semi di uno o due anni germinano come nuovi; da tre a quattro anni vanno ancora bene ma conviene seminarne qualcuno in più; da cinque anni in su conviene una prova di germinazione prima di contarci. Quando fai un ammollo (o una semina senza ammollo) puoi scegliere la bustina: i semi usati vengono tolti da soli. Per ogni bustina puoi indicare la piccantezza in **SHU** (unità Scoville): un solo valore (es. 2.200.000) oppure un intervallo (es. 30.000–50.000); lo scrivi anche con i punti delle migliaia e compare in una pillola 🌶️ sulla scheda. Le bustine salvate con la 1.0.3 restano com'erano, senza SHU, finché non le modifichi.

**Calendario.** Una volta al giorno (ora a scelta) manda i promemoria in scadenza. Controlla anche il meteo per dirti quando è il momento giusto di trapiantare (minime sopra soglia per alcuni giorni) e avvisa se le piante in giardino rischiano il freddo.

---

## Sicurezze

L'app è automatica, ma pensata per sbagliare "dal lato sicuro":

- **Tappetini**: si spengono oltre il limite del substrato (28 °C) e, se la sonda non risponde più, restano spenti; poi aspettano che si raffreddi prima di ripartire.
- **Lampada**: si spenge se l'aria è troppo calda e si riaccende solo quando è rientrata sotto la soglia di ripresa.
- **Riscaldatore dell'aria**: si spegne se l'aria supera il limite (30 °C), se il sensore non risponde più o se la serra è vuota; tra una commutazione e l'altra c'è una pausa minima, che non vale mai per le sicurezze. Nella centralina ESPHome lo stesso limite e il controllo del sensore valgono anche con Home Assistant spento; se Home Assistant resta offline il relè tiene solo una temperatura minima di sicurezza (16 °C) e solo con il sensore vivo.
- **Umidificatore**: si spegne se l'umidità arriva al massimo dello stadio o se il sensore non risponde più. Se lavora troppo a lungo di fila (di solito 30 minuti, per esempio con il serbatoio vuoto) si ferma, ti avvisa e riposa 10 minuti.
- **Valvola**: ha sempre una durata massima. In più Home Assistant la controlla: una valvola trovata aperta all'avvio viene chiusa, una aperta oltre il tempo massimo viene chiusa, e se la chiusura fallisce riprova e ti avvisa.
- **Centraline ESPHome**: ripetono gli stessi limiti **in locale**, quindi proteggono anche se Home Assistant è spento. La valvola ha un timer hardware, e dopo un riavvio tutto parte spento.
- **Allarmi**: aria troppo calda o fredda, umidità fuori scala, sonde ferme, lampada, tappetini o riscaldatore accesi ma senza assorbimento (e riscaldatore spento che assorbe), substrato asciutto, minime basse previste, valvola che non si chiude. Con una pausa tra avvisi uguali per non riempirti di notifiche.

---

## Cose da sapere

- **Sensori Zigbee**: mandano dati di rado. Alza *Sonda ferma dopo* nella scheda Serra (per esempio a 90 minuti), altrimenti l'app li considera fermi.
- **Manopola della lampada**: la Niello ha un dimmer manuale, quindi Home Assistant può solo accenderla e spegnerla. L'app ti dice a che percentuale e distanza conviene tenerla per lo stadio.
- **Ventola AeroWave**: non ho trovato un modo di comandarla da Home Assistant. L'oscillazione si cambia solo col suo tasto. Tienila alimentata sempre, oppure su una presa smart se vuoi spegnerla.
- **Comandi manuali**: se accendi o spegni a mano lampada, tappetini o riscaldatore, al giro successivo (entro un minuto) l'app rimette le cose come devono essere. Per prendere tu il controllo spegni *Automazione serra attiva*.
- **Pannello nella barra laterale**: lo vedono solo gli amministratori.
- **Chiave Gemini**: se compare un errore di quota, è il limite del piano gratuito; riprova più tardi.
- **WiFi in giardino**: la rete mesh in giardino e lo Zigbee al cancello sono deboli. Monta la centralina della valvola dove arrivano i 230 V (tettoia o futura cucina esterna) e controlla prima il segnale.

---

## Servizi

| Servizio | Cosa fa |
| --- | --- |
| `pepper_farm.water_now` | apre la valvola per N minuti |
| `pepper_farm.stop_water` | chiude la valvola |
| `pepper_farm.set_stage` | cambia stadio a un gruppo (per nome o id) |
| `pepper_farm.add_batch` | aggiunge un gruppo di piante (anche con vaso in litri o «in terra») |
| `pepper_farm.mark_fed` | segna che hai concimato un gruppo, oggi o in una data (comodo con un tag NFC) |
| `pepper_farm.ask_gemini` | fa una domanda al consulente e restituisce la risposta |

Entità create: VPD, stadio della serra, temperatura obiettivo del substrato, ore di luce, prossima e ultima irrigazione, numero di piante, prossima tappa, prossima concimazione e concimazioni da fare, allarme attivo, irrigazione in corso, interruttori *automazione serra*, *automazione umidificatore*, *automazione riscaldatore*, *automazione irrigazione*, *pausa irrigazione*, pulsanti *Irriga ora* e *Ferma*.

---

## Sviluppo

```bash
python -m venv venv && . venv/bin/activate
pip install -r requirements_test.txt
pytest
```

I test sono 161: la logica pura (VPD, termostato, umidificatore, riscaldatore, concimazione, vaso, indurimento, finestra della lampada, decisione di irrigazione, calendario, ammollo e vaschette, fotovoltaico, storico, raccolti, semi e foto) e l'integrazione completa su Home Assistant (configurazione, sicurezze, notifiche, pannello e scheda via websocket).

Le centraline ESPHome sono verificate come configurazione (`esphome config`); la compilazione e la prova sul campo vanno fatte con la tua scheda.
