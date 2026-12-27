# Muro Box N20 — Phygital MIDI Pipeline & Web Controller

Sistema modulare per convertire brani audio/MIDI nel formato meccanico del **Muro Box N20** (20 lamelle diatoniche in Do Maggiore, `C3–A5`), validarli, simularli acusticamente e suonarli dal vivo via **Web Bluetooth (BLE MIDI)** con modalità **Unplugged Duet** e **Web NFC**.

---

## Struttura del Progetto

- `pipeline/` — Pipeline Python (Fasi 1–3):
  - **Fase 1:** Validatore meccanico N20 (`validator.py`) e Simulatore acustico carillon (`simulator.py`, FluidSynth SF2 + motore integrato zero-dipendenze).
  - **Fase 2:** Conversione MP3/WAV → MIDI Format 0 N20 (`audio_prep.py` → `pitch_tracker.py` → `adapter.py` → `quantizer.py` → `converter.py`).
  - **Fase 3:** Allineamento temporale **DTW** tra voce e MIDI + esportazione **Duet Pack** (`duet.py`).
- `web/` — Web App SPA (**Vite + React + TypeScript**) pronta per locale e **Cloudflare Pages**:
  - Pettine interattivo a 20 lamelle (`C3–A5`) cliccabile e animato in tempo reale.
  - **Driver Web Bluetooth BLE MIDI** per suonare direttamente sul Muro Box N20 fisico (più modalità BLE Mock e pulsante Panic).
  - **Simulatore Acustico Web Audio** + **Validatore N20** in browser con adattamento 1-click.
  - **Unplugged Duet Mixer:** caricamento Duet Pack (`.mid` + `vocals.wav/mp3` + `meta.json`), offset sync `±500 ms`, EQ sottrattivo `400–600 Hz`, compressore ottico e riverbero stanza.
  - **Web NFC Jukebox** (lettura/scrittura tag NTAG213/215 su Chrome Android + dischi virtuali su desktop).
  - **Open API Client** in modalità Mock (pronto per `api-key`/`device_sn` via proxy).
- `worker/` — **Cloudflare Worker** CORS proxy per `https://api.murobox.com/muro_api/v1/`.
- `colab/` — Notebook **Google Colab** (`murobox_n20_converter.ipynb`) per eseguire la conversione HTDemucs + Basic Pitch su GPU online ed esportare lo stesso Duet Pack.

---

## 1. Uso della Pipeline Python (Locale)

```powershell
# Validare un file MIDI contro le regole meccaniche N20
pipeline\.venv\Scripts\python.exe -m pipeline.cli validate output\demos\twinkle_n20_valid.mid

# Adattare un qualsiasi MIDI esistente al pettine N20 (Format 0 + anteprima WAV)
pipeline\.venv\Scripts\python.exe -m pipeline.cli adapt-midi percorso\brano.mid -o output\mio_brano

# Convertire un MP3/WAV in un pack N20 (separazione + pitch tracking + adattamento + quantizzazione)
pipeline\.venv\Scripts\python.exe -m pipeline.cli convert percorso\canzone.mp3 -o output\mia_canzone

# Creare un Unplugged Duet Pack con allineamento DTW tra MIDI e voce isolata
pipeline\.venv\Scripts\python.exe -m pipeline.cli duet-pack output\mia_canzone\song.mid percorso\vocals.wav -o output\mia_canzone_duet

# Eseguire la suite di test automatici
pipeline\.venv\Scripts\python.exe -m pytest -v pipeline\tests
```

> **Nota ML (opzionale):** per usare **HTDemucs** e **Basic Pitch** in locale (oltre al motore leggero `HPSS + pYIN` già attivo), installa `pipeline\requirements-ml.txt` oppure usa il notebook `colab\murobox_n20_converter.ipynb` su GPU T4 gratuita.

---

## 2. Avvio Web App in Locale (con BLE MIDI)

```powershell
Set-Location web
npm run dev
```

Apri **Chrome o Edge** su `http://localhost:5173`:
- **Web Bluetooth (BLE MIDI)** funziona nativamente su `localhost`! Accendi il Muro Box N20, assicurati che il BLE MIDI sia attivo e clicca **Connetti N20** in alto a destra.
- Puoi anche usare **Carica .mid / Duet Pack** selezionando insieme `song.mid`, `vocals.wav` e `meta.json` generati dalla pipeline Python.

---

## 3. Deploy su Cloudflare Pages + Cloudflare Worker

1. **Cloudflare Worker (CORS Proxy):**
   ```powershell
   Set-Location worker
   npx wrangler secret put MUROBOX_API_KEY   # opzionale, per non esporre la key nel browser
   npx wrangler deploy
   ```
2. **Cloudflare Pages (Frontend SPA):**
   - Root directory: `web`
   - Build command: `npm run build`
   - Output directory: `dist`
   - Una volta online via HTTPS, anche **Web NFC** sarà attivo su Chrome Android.
