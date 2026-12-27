# **Muro Box N20: Phygital Jukebox, MIDI Converter & Unplugged Duet**

Comprehensive Engineering Workflow & Implementation Architecture

# **Overview**

The Muro Box N20 Phygital Jukebox & Duet Project bridges tangible computing, digital signal processing (DSP), and precision mechanical acoustics. The system couples an automated MP3-to-MIDI algorithmic conversion pipeline with an NFC-driven physical terminal, an engineered acoustic resonance body ("loudbox"), and an "Unplugged Duet" execution runtime that pairs isolated studio vocals with mechanical music box accompaniment.

| Workflow Phase | Primary Deliverables | Target Technologies & Protocols |
| :---- | :---- | :---- |
| **Phase 1: Pre-Hardware Simulation** | Rule validation scripts & synthetic audition pipeline | Python, `mido`, `pretty_midi`, FluidSynth, SoundFont (SF2) |
| **Phase 2: MP3-to-MIDI Pipeline** | Polyphonic-to-diatonic transposition & time quantization engine | Librosa, Demucs, Basic Pitch, C Major mapping algorithms |
| **Phase 3: Unplugged Duet Mode** | Vocal de-mixing, dynamic warping alignment, spatial wet mix | HTDemucs, Dynamic Time Warping (DTW), Parametric EQ |
| **Phase 4: Web Prototyping** | Web NFC client & Cloudflare CORS gateway | Single Page App (SPA), Web NFC API, Cloudflare Workers |
| **Phase 5: Playback Control** | Cloud API client & offline BLE MIDI central driver | Muro Box Open API (HTTPS), ESP32 BLE MIDI Client |
| **Phase 6: Hardware & Loudbox** | Physical player enclosure, 3D media, & acoustic amplifier | ESP32, PN532, NTAG213/215, WS2812B, Resonant Tonewood |

# **Phase 1: Python Script Validation & Acoustic Simulation**

Before deploying code to embedded hardware or edge microcontrollers, mechanical comb limitations and timing rules must be validated algorithmically within an isolated runtime environment.

## **Step 1.1 — MIDI Validation Script**

* **Mechanical Rule Checker:** Build a Python verification suite using `mido` or `pretty_midi` to inspect target MIDI files against the physical constraints of the Muro Box N20.  
* **Polyphony Thresholding:** Detect concurrent notes that exceed the comb’s mechanical recovery threshold. Prevent physical plucking jamming by enforcing minimum delta intervals between adjacent strikes.  
* **Range Verification:** Flag or reject note events operating outside the physical comb boundaries.

## **Step 1.2 — Acoustic MIDI Simulator**

* **SoundFont Synthesis:** Render single-track, processed MIDI files via FluidSynth using a specialized music box SoundFont (SF2) to simulate metallic comb response.  
* **Rapid Iteration Cycle:** Enable instantaneous auditory feedback on quantization quality, harmonic compromises, and transposition artifacts prior to physical hardware testing.

# **Phase 2: MP3-to-MIDI Conversion Pipeline**

The physical Muro Box N20 comb features exactly 20 diatonic steel blades tuned to the natural C Major scale (spanning C3 to A5) without accidental semitones (sharps/flats). Converting standard master recordings into playable sequences requires an automated, constraint-driven transformation pipeline.

```
[Raw Audio File: MP3/WAV]
           │
           ▼
[Step 2.1: Audio Ingestion, Mono Conversion & Vocal/Lead Demixing]
           │
           ▼
[Step 2.2: Pitch Tracking & Key Transposition to C Major]
           │
           ▼
[Step 2.2: Range Clamping (C3–A5) & Diatonic Note Snapping]
           │
           ▼
[Step 2.3: Grid Quantization (1/8 & 1/16) & Duration Truncation]
           │
           ▼
[Step 2.4: Single-Track N20-Compliant Standard MIDI (.mid)]
```

## **Step 2.1 — Audio Ingestion & Pre-Processing**

* Normalize raw audio to \-1.0 dBFS Peak and downmix multi-channel tracks to mono.  
* Deploy source separation to strip percussive elements, sub-bass, and dense harmonic pads, isolating the monophonic or dominant melodic topline.

## **Step 2.2 — Range Filtering & Diatonic Mapping**

* **Key Detection & Global Transposition:** Analyze input pitch distributions to detect key signatures, transposing the entire melody globally to the nearest C Major root to maximize natural diatonic hits.  
* **Range Clamping:** Constrain incoming notes strictly within the physical boundaries:

\$\$\\text{Pitch Range} \\in \[C\_3, A\_5\]\$\$

* Notes outside this boundary are octave-shifted iteratively until compliant; persistent outliers are filtered out.  
* **Accidental Remapping:** Apply deterministic nearest-neighbor snapping for passing chromatic tones (sharps/flats) to prevent clashing intervals while preserving melodic motion.

## **Step 2.3 — Quantization & Timing Adjustments**

* Snap note onset times strictly to a rhythmic grid (quarter, eighth, or sixteenth intervals based on song tempo).  
* Truncate note lengths to ultra-short impulse triggers (\$\<50\\text{ ms}\$) to match the instantaneous physical excitation of mechanical comb tines, discarding sustained note-off dependencies.

## **Step 2.4 — Single-Track MIDI Export**

* Serialize compliant note events into Format 0 (single-track) MIDI files, applying standardized metadata and target tempo markings ready for cloud transmission or BLE streaming.

# **Phase 3: Unplugged Duet Mode**

The "Unplugged Duet" mode creates a hybrid performance blending the organic acoustic chime of the Muro Box comb with an isolated human vocal stem played through digital sound output.

## **Step 3.1 — Vocal De-Mixing & Isolation**

* Run raw mixed audio through advanced deep-learning source separation models (e.g., Demucs / HTDemucs v4).  
* Extract a dry, clean monophonic vocal stem, discarding instrumental bleeding and high-frequency phase artifacts.

## **Step 3.2 — Temporal Alignment (Dynamic Time Warping)**

* **Energy Envelope Analysis:** Calculate the root-mean-square (RMS) energy envelopes and spectral flux of the extracted vocal performance.  
* **DTW Alignment:** Apply Dynamic Time Warping (DTW) to compute time-drift deltas between vocal syllable onsets and mechanical MIDI pluck points, aligning the audio buffer timeline to compensate for human rubato and mechanical solenoid activation lag.

## **Step 3.3 — Dual-Stream Rendering & Spatial Mix**

* **Digital-Physical Interlocking:** Trigger synchronized playback of the vocal track over local speakers concurrently with the physical Muro Box comb performance (or its SoundFont digital twin).  
* **Vocal Processing Chain:**  
  * *Subtractive EQ:* Carve out boxy mid-range resonances (\$400\\text{ Hz} \- 600\\text{ Hz}\$) to allow the mechanical comb fundamental frequencies to cut through cleanly.  
  * *Dynamics Management:* Apply soft-knee optical compression (2:1 to 3:1 ratio) to stabilize dynamic swings without introducing pumping artifacts.  
  * *Acoustic Blending:* Route the vocal stem into a subtle room/spring impulse response (IR) reverb, matching the physical acoustic decay of the metal comb and resonant loudbox enclosure.

# **Phase 4: Web App Prototyping & API Testing**

Prior to permanent hardware fabrication, an agile web-based test harness validates end-to-end communication, authentication, and user flow.

## **Step 4.1 — Single Page Application (SPA) Deployment**

* Host a responsive, static web client via GitHub Pages or Cloudflare Pages.  
* Provide an intuitive interface for selecting songs from a serverless library, uploading new audio tracks, triggering automated conversion pipelines, and monitoring device state.

## **Step 4.2 — Web NFC API Validation**

* Leverage the native Web NFC API supported by Chrome on Android devices.  
* Read raw NDEF payloads from physical NFC tags directly within the browser, triggering automated test execution pipelines without requiring intermediate microcontrollers.

## **Step 4.3 — CORS Gateway Architecture**

* Resolve Cross-Origin Resource Sharing (CORS) restrictions inherent to browser-originated calls aimed at `api.murobox.com`.  
* Deploy an edge-based Cloudflare Worker proxy that intercepts client requests, attaches required authentication headers, forwards calls to Muro Box endpoints, and appends valid `Access-Control-Allow-Origin` response headers.

# **Phase 5: Song Loading & Playback Control**

System architecture supports two distinct operational topologies depending on environment, network accessibility, and latency parameters.

```
Topology A: Cloud REST Flow (Wi-Fi)
[NFC Tag] ──► [ESP32 / Phone] ──► [Muro Box Cloud API] ──► (Wi-Fi) ──► [Muro Box N20]

Topology B: BLE MIDI Flow (Local / Offline)
[NFC Tag] ──► [ESP32 (BLE Central)] ──► (Direct BLE Packets) ──► [Muro Box N20]
```

## **Architectural Comparison**

| Dimension | Option A: Official Open API (REST) | Option B: BLE MIDI (Local Offline) |
| :---- | :---- | :---- |
| **Connectivity** | Wi-Fi 802.11 b/g/n (Internet required) | Bluetooth Low Energy 4.2 / 5.0 |
| **Control Unit** | Browser / Cloud Worker / ESP32 | ESP32 configured as BLE Central |
| **Payload Delivery** | API Song ID reference payload | Direct raw MIDI Note On/Off packet streaming |
| **Latency** | Network-dependent (\$200\\text{ ms} \- 1000\\text{ ms}\$) | Low real-time latency (\$\<25\\text{ ms}\$) |
| **Offline Support** | No (Fails on WAN outage) | Yes (100% autonomous operation) |
| **Maintenance** | Managed via official Muro Box application | Requires local flash storage management |

## **Option A Implementation (REST API)**

* Retrieve user `api-key` and `device_sn` from official application settings.  
* Dispatch secure POST payloads:  
  * **Target Endpoint:** `POST https://api.murobox.com/muro_api/v1/devices/play_song/`  
  * **Headers:** `api-key: [SECURE_KEY]`, `Content-Type: application/json`  
  * **Payload:** `{"device_sn": "N20_XXXXX", "song_id": 12345}`  
* Supplementary control via `/play_playlist/` and `/stop_playing/` routes.

## **Option B Implementation (BLE MIDI)**

* ESP32 scans for peripheral UUID advertising `MUROBOX-MIDI`.  
* Pair as BLE Central and discover the standard MIDI Service and I/O Characteristics.  
* Read pre-transposed, compliant 20-note MIDI sequences directly from ESP32 LittleFS/SPIFFS or an integrated microSD card module.  
* Stream structured 3-byte MIDI packets (`0x90`, note pitch, velocity) in real-time according to target BPM tick delays.

# **Phase 6: Phygital Hardware Integration & Acoustic Loudbox**

The physical jukebox enclosure pairs tactile media with electro-acoustic amplification, transforming algorithmic outputs into an engaging object.

## **Step 6.1 — Microcontroller & Reader Interfacing**

* **Processing Core:** ESP32-WROOM-32 development board (managing Wi-Fi/BLE communication, touch/NFC polling, and visual addressable bus lines).  
* **NFC Transceiver Module:** NXP PN532 interfaced via I2C or high-speed UART for stable, high-throughput NDEF frame extraction (superior to generic RC522 SPI implementations).

## **Step 6.2 — Physical Media & NDEF Payloads**

* Embed NTAG213 or NTAG215 micro-stickers (20–25 mm diameter, thin 0.3–0.5 mm profile) into tactile media.  
* Store structured JSON payloads directly within the standardized NDEF text field:

n  
{  
"id": 48291,  
"t": "Clair de Lune",  
"bpm": 100,  
"duet": true  
}

```

* Decoupling the ID payload allows re-associating physical tokens with completely new arrangements via any smartphone without recompiling or flashing firmware.

### Step 6.3 — 3D-Printed Tactile Media Concepts
* **Form Factor Iterations:**
  * *Concept 1 (Mini Turntable Disc):* 50–60 mm disc resembling a miniature vinyl record with a recessed circular center label.
  * *Concept 2 (Vertical Slot / Polaroid Cartridge):* Rigid rectangular cards inserted into a vertical "Now Playing" lectern.
  * *Concept 3 (Vintage Arcade Token):* 35 mm weighted coins dropped past a chute-mounted reader array.
* **Fabrication Note:** Implement pause-at-height routines within slicing software to embed NFC tags inside internal 26 mm x 0.8 mm encapsulated voids, yielding completely seamless injection-molded-style tokens.

### Step 6.4 — Interaction Logic & Lighting States
* **Presence Polling vs. One-Shot:**
  * *Continuous Presence:* Placing media starts playback; removing media triggers `/stop_playing/` or halts BLE packet streams.
  * *One-Shot Trigger:* Insertion registers an immediate trigger, allowing token removal while playback continues.
* **Illumination Engine:** Addressable ring consisting of 8–12 warm amber WS2812B LEDs or edge-lit COB strips signaling system states:
  * *Standby:* Low-intensity organic breathing curve ($0.5\text{ Hz}$).
  * *Read Success:* Single high-luminance pulse ($200\text{ ms}$).
  * *Active Playback:* Smooth clockwise rotating chaser synchronized to track tempo.
  * *Stop/Eject:* Gradual linear fade-out to zero luminance.

### Step 6.5 — Acoustic Loudbox Enclosure
* **Acoustic Design Principles:** The small footprint of the stock Muro Box limits low-frequency projection. Enclosing it in a resonant acoustic loudbox significantly increases mechanical tine volume and presence.
  * *Direction 1 (Passive Resonant Enclosure):* 2–3 mm Baltic birch or tonewood acoustic chassis incorporating calculated sound holes and internal mechanical coupling bridges.
  * *Direction 2 (Gramophone Horn):* Conical or exponential horn wave-guide coupled to the comb chamber, maximizing directional acoustic output.
  * *Direction 3 (Electro-Acoustic Hybrid):* Surface transducer/exciter coupled directly to the timber base plate, driven by a compact 5W Class-D amplifier module to deliver vocal playback directly through the same wooden chassis as the mechanical music box.
* **RF Shielding Rule:** Maintain a strict physical clearance of at least $10\text{ mm}$ between the PN532 loop antenna and any metallic chassis components, structural steel bolts, or ground planes to avoid de-tuning the 13.56 MHz resonant field.

## Suggested Immediate Next Steps

1. **Phase 1 Validation Suite:** Complete the Python script applying C Major diatonic transposition and comb polyphony collision filtering on test MIDI corpora.
2. **Synthetic Auditioning:** Integrate FluidSynth SF2 rendering to verify musical fidelity without physical hardware access.
3. **Vocal Stem Syncing Test:** Process a selected track using HTDemucs, generating a monophonic lead line and testing dynamic time warping alignment against the filtered MIDI timeline.
4. **Hardware Bench Testing:** Assemble the ESP32, PN532 breakout, and addressable LED ring on a breadboard; flash basic NDEF parsing firmware using sample NTAG213 tags.
5. **Enclosure Modeling:** Draft initial CAD models for the 3D-printed miniature turntable tokens and test the pause-at-height internal tag embedding routine.
```

