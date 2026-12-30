# attimino-data

Dati statici per l'app Attimino (orari e fermate di ATM Milano e Trenord S).
Il codice dell'app è in un repository separato.

## File pubblicati (cartella `data/`)
- `orari.json`: orari programmati di metro e tram (fonte: GTFS del Comune di Milano).
- `lines.json`: linee di superficie con fermate e percorsi (stessa fonte).
- `stops.tsv`, `metro.tsv`: elenco fermate e stazioni metro.
- `trenord.json`: orari programmati delle linee S (fonte: GTFS Trenord, feed mdb-855 su Mobility Database).
- `aggiornato.txt`: data dell'ultimo aggiornamento.

## Aggiornamento
Il workflow `Aggiorna dati` gira il 1 gennaio, 1 maggio e 1 settembre alle 03:00 UTC, e si può lanciare a mano dalla scheda Actions.
Se i dati cambiano, fa un commit con i file nuovi.

Il segreto `MOBILITY_DB_TOKEN` (refresh token di Mobility Database) va nelle impostazioni del repository: Settings > Secrets and variables > Actions. Non va mai scritto nei file.

## Licenze e attribuzione
- Dati ATM/Comune di Milano: da verificare la licenza sul portale dati.comune.milano.it prima di pubblicare l'app.
- Dati Trenord: da verificare le condizioni del feed sul Mobility Database.
