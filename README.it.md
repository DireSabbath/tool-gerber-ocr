> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Esportazione OCR dei designatori di serigrafia Gerber

Finestra di programma autonoma (non un browser): dopo aver importato un Gerber RS-274X, verifica prima l'orientamento della scheda e spunta i layer, poi seleziona con un rettangolo le piazzole identiche per estrarre le coordinate, elimina i pannelli in eccesso lasciandone uno solo, apri «Correzione OCR in tempo reale dei designatori» per riconoscere i designatori di serigrafia e infine esporta. Barra dei layer a sinistra, barra delle coordinate a destra; la larghezza di entrambe le colonne si adatta al contenuto al caricamento, e la tela di anteprima esegue zoom e trascinamento come Yuhua GerView.

1. **File → Apri file** (RS-274X / `.gbx`, inclusi `to`/`ts` senza estensione), conferma il lato superiore/inferiore e spunta i layer necessari
2. Sul layer piazzole/pasta saldante, **seleziona con un rettangolo le piazzole identiche** per estrarre le coordinate; dopo aver selezionato una regione, usa il menu contestuale **Mantieni solo il pannello selezionato** per togliere gli altri pannelli
3. **File → OCR designatori** apre «Correzione OCR in tempo reale dei designatori»: spunta **Etichettatura automatica** per scansionare la serigrafia (C63, U11…) e applicarla ai componenti; se non è spuntata vengono mostrati solo i grafici e si digita il designatore dopo il clic. F1/F2 precedente/successivo
4. **File → Esporta** CSV, Excel, PDF del disegno dei designatori

Le schede di esempio (`111/`, `DS2L02196A/`, `灯板.gbx`) non sono nell'albero Git; vedi `business-gerber-data.zip` in «Materiale di riferimento / file grandi» qui sotto. Dopo averlo estratto nella radice del repository, la finestra carica `DS2L02196A` automaticamente all'avvio.

## Ambito

Solo quattro passi: importare il Gerber RS-274X e confermare orientamento/layer → selezionare le piazzole, estrarre le coordinate e mantenere un solo pannello → correzione OCR in tempo reale dei designatori (l'etichettatura automatica è attivabile) → esportare CSV / Excel / PDF del disegno dei designatori.

Non include programmazione SMT, MES, librerie componenti, feeder, insegnamento macchina, operazioni sui layer Yamaha/ODB/DXF/foratura/netlist/CAM, né un front end web.

## Installazione

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## Finestra di programma autonoma

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

Il titolo della finestra è `Gerber 位号识别`: tela Gerber nera, piazzole magenta, serigrafia bianca, mirino bianco a tutta finestra (punto rosso all'incrocio), HUD in alto a sinistra (coordinate/zoom/**positivo negativo**/**layer delle coordinate**). La barra dei menu superiore è **File / Visualizza / Layer / Modifica / OCR designatori**. Il menu File contiene Apri file / Svuota layer / OCR designatori / Esporta / Negli appunti. **Apri file** mostra «Importazione file» (Gerber RS-274X, è possibile scegliere più layer); dopo l'importazione vengono caricati solo i layer, le coordinate non vengono estratte e l'OCR non parte automaticamente. Usa prima la vista per confermare il lato superiore/inferiore, poi spunta a sinistra il layer delle piazzole o della pasta saldante; il clic destro su un layer consente **positivo/negativo di un singolo layer, rotazione, specchiatura, spostamento fine**. Dopo aver selezionato con un rettangolo piazzole identiche, clic destro **Estrai coordinate dalle piazzole selezionate**, oppure usa il menu Modifica **Seleziona piazzole identiche** / **Scheda LED rotonda** / **Estrai coordinate di piazzole identiche a 45° 1/2** / **Ruota layer di 90°** / **Applica coordinate del centro piazzola ai componenti identici**. **Seleziona piazzole identiche** estende l'evidenziazione per dimensione (L/A) e non tratta l'intero rettangolo come un unico footprint, cosa che perderebbe la maggior parte delle piazzole; **Scheda LED rotonda** estrae con un clic i LED di tutti gli angoli come fa Yuhua (angolo diagonale 2); il menu Layer e il clic destro consentono **Ruota di 90°**. Quando ci sono coordinate, il clic destro consente **Elimina componenti selezionati**, **Mantieni solo il pannello selezionato**, **Rifila layer**, **Unisci i pannelli in una scheda**. L'origine è l'angolo in basso a sinistra dell'AABB delle piazzole selezionate. **File → OCR designatori** apre «Correzione OCR in tempo reale dei designatori»: l'etichettatura automatica è spuntata per impostazione predefinita, RapidOCR scansiona la serigrafia e la applica ai componenti; se non è spuntata vengono mostrati solo i grafici e, dopo aver cliccato un componente, si digita nella casella «Designatore». F1/F2 passano al precedente/successivo. I risultati vengono scritti nella barra delle coordinate a destra della finestra (Designatore / X(mm) / Y(mm) / Rotazione / Layer), con la barra dei layer a sinistra; la larghezza di entrambe le colonne è misurata all'inizializzazione da intestazioni e contenuto delle celle, e le barre laterali sinistra e destra si espandono finché il testo non è del tutto visibile (le colonne restano comunque trascinabili). La barra inferiore distribuisce coordinate relative / zoom / nome del layer / stato in base alla larghezza della finestra, accorcia il testo troppo lungo e lo mostra per intero in un suggerimento, così non si sovrappongono mai. **Svuota layer** scarica il Gerber, le coordinate e l'anteprima, e la tela torna vuota (l'immagine di base importata non resta). Lo zoom e il trascinamento della tela seguono Yuhua GerView pcbImagePanel: la rotellina trasforma subito l'ultimo fotogramma vettoriale 1:1, il trascinamento con il tasto destro sposta quel fotogramma, l'incrocio del mirino è un punto rosso; i riquadri dei componenti sono sempre sovrapposti in coordinate mondo; il ridisegno vettoriale con antialiasing avviene quando la finestra è inattiva. L'esportazione chiede prima il lato (superiore T / inferiore B) e scrive CSV / Excel / PDF del disegno dei designatori.

Questo programma ha solo la finestra desktop, senza modalità batch da riga di comando per l'utente. `python -m gerber_ocr` apre semplicemente la finestra.

## Convenzioni sui nomi dei layer

| Ruolo | Indizi di riconoscimento |
|------|----------|
| Serigrafia | `SY`, `silk`, `gto`, `to`, `.gts` tratti di maschera saldante (quando non c'è un overlay) |
| Coordinate pasta saldante | `SolderPaste`, `钢网`, `paste`, `gtp` |
| Piazzole/rame | `TP`, `.gtl` / `.gbl` |

## Test

```bash
python -m pytest tests -q
```

Senza i Gerber aziendali scaricati, i casi che dipendono da `111/`, `DS2L02196A/`, `灯板.gbx` vengono **saltati** (la CI non diventa rossa) e il motivo dello skip contiene il comando di download. Per eseguire localmente i test completi a livello di scheda:

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## Come registrare una dimostrazione

1. Dopo aver installato le dipendenze, avvia la finestra desktop nella radice del repository:
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   Se gli esempi sono già estratti, `DS2L02196A` viene caricato automaticamente (se la cartella non c'è, clicca «Apri» e scegli un Gerber).
2. Avvia la registrazione dello schermo (Windows: Win+G o OBS; macOS: Cmd+Shift+5; Linux: OBS / `ffmpeg -f x11grab`). Basta registrare solo la finestra del programma.
3. Procedi in questo ordine:
   - Muovi il mouse sulla tela nera per mostrare il mirino a tutta finestra, le coordinate in tempo reale e lo zoom in alto a sinistra; la rotellina ingrandisce subito l'ultimo fotogramma vettoriale (non un PNG a scalini).
   - Dopo aver importato il Gerber, conferma l'orientamento della scheda, spunta il layer delle piazzole, seleziona le piazzole con un rettangolo per estrarre le coordinate; se serve, mantieni solo il pannello selezionato.
   - Apri **File → OCR designatori**, spunta l'etichettatura automatica e nella barra delle coordinate a destra compaiono designatori come C63 e U11.
   - Clicca **File → Esporta**, scegli il lato `T`, conferma e scegli una cartella vuota per generare CSV / Excel / PDF del disegno dei designatori.
   - (Facoltativo) Clicca **Visualizza → Negativo** / **Positivo** per cambiare polarità, poi **File → Apri file** per caricare un altro set di esempi.
4. Ferma la registrazione. Circa 45–90 secondi bastano per rendere chiaro il flusso.

## Materiale di riferimento / file grandi

Gli elementi seguenti sono stati tolti dall'albero Git e spostati nella pre-release privata [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) (**non** sovrascrivere il tag esistente `windows-portable`). Il vecchio `yuhua-ref` è stato incorporato in quella release come `yuhua-smt-install.zip`. Test e CI **non hanno bisogno** di questi file; la loro assenza non è un guasto del prodotto.

| Percorso originale | Risorsa della release | Descrizione |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | Programma di installazione MES di riferimento (circa 41MB di exe + disinstallatore). **Solo per confronto in campo, non è un prodotto.** Non includere installer craccati/di terze parti nel pacchetto portatile né in altre release del prodotto. |
| Vecchio `yuhua-ref` | `yuhua-smt-install.zip` | Programma di installazione Yuhua SMT fast programming system / GerView (riferimento per layout e pipeline Gerber). **Non è un prodotto, non includerlo nel pacchetto portatile.** Contiene la configurazione SQL; non committare l'ini in Git. |
| Interfaccia estratta dall'installer | `yuhua-ui.zip` | Finestra GerView, righelli, icone della barra strumenti, colori del layer delle coordinate. **Non è un prodotto, non includerlo nel pacchetto portatile.** Non contiene l'ini SQL. Usalo per allineare lo stile; non serve estrarre l'intero installer. |
| `demo.mp4` | `demo.mp4` | Registrazione dimostrativa (circa 12.5MB) |
| `video/` (28 `.mp4`, prima su Git LFS) | `video.zip` | Raccolta di video dimostrativi di riferimento (circa 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | Dati Gerber aziendali (un zip; estrailo di nuovo nella radice del repository) |

Download (richiede accesso in lettura a questo repository privato):

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

Estraendo `smt-mes.zip` si ottiene `SMT生产管理系统/`; estraendo `video.zip` si ottiene `video/*.mp4`; estraendo `business-gerber-data.zip` si ottengono `111/`, `DS2L02196A/`, `灯板.gbx`. Questi percorsi sono già in `.gitignore`; non committarli di nuovo. Il manifest e lo SHA256 sono in `MANIFEST.txt` della stessa release.

Questa volta **la cronologia Git non è stata riscritta**: i vecchi commit contengono ancora puntatori e oggetti LFS. Clonare l'attuale `main` non scarica più questi blob; recuperare la quota LFS di GitHub richiederebbe una pulizia separata della cronologia.

## Pacchetto portatile Windows (senza installare Python)

Il programma, Python a 64 bit, i modelli OCR e la finestra di disegno WinForms sono raccolti in una cartella che si copia su Windows 10/11 e si avvia con un doppio clic.

Compila e sovrascrive la pre-release rolling con un solo comando dalla radice del repository:

```bash
python pack/publish_rolling.py
```

**Ogni merge in `main` ripubblica un pacchetto**; viene eseguito solo nell'ambiente cloud, non tramite GitHub Actions. Un Cloud Agent ospitato da Cursor **non esegue `sessionStart`**, quindi `.cursor/hooks.json` confronta **`origin/main`** con il commit del pacchetto rolling attuale su **`stop` e `afterAgentResponse`**; quando main contiene modifiche di prodotto non pubblicate, l'hook esegue da sé `python pack/publish_rolling.py --ref origin/main` su questa macchina (timeout di 600 secondi). I branch di funzionalità non uniti a main non vengono impacchettati. Se lo stesso commit di main è già stato compilato, viene saltato. I log di build vanno su stderr; l'hook scrive solo JSON su stdout.

Si ottengono `dist/GerberOCR-windows/` e `dist/GerberOCR-windows.zip`, caricati su [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) sovrascrivendo lo zip con lo stesso nome. Solo compilazione, senza pubblicare:

```bash
python pack/build_windows_portable.py
```

Su Windows estrai e fai doppio clic su `GerberOCR.bat`. Non separare la cartella `runtime`. Non serve avere Python, pip o Tesseract preinstallati. Basta scaricare `GerberOCR-windows.zip` dalla pagina. Ogni compilazione riuscita sovrascrive lo stesso file.
