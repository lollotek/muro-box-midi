import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Bluetooth,
  BluetoothOff,
  CheckCircle2,
  Cloud,
  Disc3,
  Mic,
  Music,
  Pause,
  Play,
  Radio,
  ShieldAlert,
  Sliders,
  Square,
  Upload,
  Volume2,
  Wand2,
} from 'lucide-react';
import {
  DEFAULT_DUET_DSP,
  DuetDspSettings,
  DuetPlaybackEngine,
} from './audio/duetEngine';
import { MusicBoxSynth } from './audio/musicBoxSynth';
import { BleDeviceInfo, BleMidiDriver } from './ble/bleMidi';
import { CombVisualizer } from './components/CombVisualizer';
import {
  CloudSongItem,
  MuroBoxOpenApiClient,
  OpenApiConfig,
} from './api/muroBoxApi';
import {
  N20_KEY_TO_MIDI,
  SongData,
  adaptEventsForN20,
  getDemoSongs,
  parseMidiFile,
  validateNoteEvents,
} from './midi/n20Specs';
import {
  NfcTokenPayload,
  VIRTUAL_DESKTOP_TOKENS,
  isWebNfcSupported,
  startNfcScan,
  writeNfcToken,
} from './nfc/webNfc';

type TabId = 'player' | 'nfc' | 'cloud';

function formatTime(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  return `${min}:${sec.toString().padStart(2, '0')}`;
}

export function App() {
  const demoSongs = useMemo(() => getDemoSongs(), []);
  const [songs, setSongs] = useState<SongData[]>(demoSongs);
  const [selectedSongId, setSelectedSongId] = useState<string>(demoSongs[0].id);
  const currentSong = useMemo(
    () => songs.find((s) => s.id === selectedSongId) ?? songs[0],
    [songs, selectedSongId]
  );

  const [activeTab, setActiveTab] = useState<TabId>('player');
  const [activeNotes, setActiveNotes] = useState<Set<number>>(new Set());
  const [isPlaying, setIsPlaying] = useState(false);
  const [positionMs, setPositionMs] = useState(0);
  const [dsp, setDsp] = useState<DuetDspSettings>(DEFAULT_DUET_DSP);
  const [vocalFileName, setVocalFileName] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>('Pronto. Usa il Simulatore o collega il Muro Box N20 via BLE.');

  // BLE state
  const [bleInfo, setBleInfo] = useState<BleDeviceInfo>({
    name: 'Nessun dispositivo',
    id: '',
    state: 'disconnected',
  });
  const bleSupported = BleMidiDriver.isSupported();

  // NFC state
  const nfcSupported = isWebNfcSupported();
  const [nfcScanning, setNfcScanning] = useState(false);
  const nfcAbortRef = useRef<AbortController | null>(null);
  const [lastNfcPayload, setLastNfcPayload] = useState<NfcTokenPayload | null>(null);

  // Cloud Open API state (Mock by default)
  const [apiConfig, setApiConfig] = useState<OpenApiConfig>(() => {
    try {
      const saved = localStorage.getItem('murobox_openapi_cfg');
      if (saved) return JSON.parse(saved) as OpenApiConfig;
    } catch {
      // ignore
    }
    return {
      mode: 'mock',
      proxyBaseUrl: '/api/muro',
      apiKey: '',
      deviceSn: '',
    };
  });
  const [cloudQuery, setCloudQuery] = useState('');
  const [cloudSongs, setCloudSongs] = useState<CloudSongItem[]>([]);
  const [cloudLog, setCloudLog] = useState<string>('Modalità Mock attiva (nessuna API key richiesta).');

  // Core engine refs
  const synthRef = useRef<MusicBoxSynth | null>(null);
  const bleRef = useRef<BleMidiDriver | null>(null);
  const engineRef = useRef<DuetPlaybackEngine | null>(null);
  const apiRef = useRef<MuroBoxOpenApiClient | null>(null);

  const flashNote = useCallback((midiNote: number) => {
    setActiveNotes((prev) => {
      const next = new Set(prev);
      next.add(midiNote);
      return next;
    });
    window.setTimeout(() => {
      setActiveNotes((prev) => {
        if (!prev.has(midiNote)) return prev;
        const next = new Set(prev);
        next.delete(midiNote);
        return next;
      });
    }, 260);
  }, []);

  // Initialize engines once
  useEffect(() => {
    const synth = new MusicBoxSynth();
    const ble = new BleMidiDriver((info) => setBleInfo(info));
    const engine = new DuetPlaybackEngine(synth, ble, {
      onNotePluck: (note) => flashNote(note),
      onProgress: (pos, playing) => {
        setPositionMs(pos);
        setIsPlaying(playing);
      },
    });
    synthRef.current = synth;
    bleRef.current = ble;
    engineRef.current = engine;
    apiRef.current = new MuroBoxOpenApiClient(apiConfig);
    engine.setSong(demoSongs[0]);

    return () => {
      engine.stop();
      ble.disconnect();
      nfcAbortRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Sync song to engine when changed
  useEffect(() => {
    if (engineRef.current && currentSong) {
      engineRef.current.setSong(currentSong);
      setPositionMs(0);
      setIsPlaying(false);
    }
  }, [currentSong]);

  // Sync DSP settings
  useEffect(() => {
    engineRef.current?.updateSettings(dsp);
  }, [dsp]);

  // Sync Open API config
  useEffect(() => {
    apiRef.current?.updateConfig(apiConfig);
    try {
      localStorage.setItem('murobox_openapi_cfg', JSON.stringify(apiConfig));
    } catch {
      // ignore
    }
  }, [apiConfig]);

  // Validation report for active song
  const validation = useMemo(
    () => validateNoteEvents(currentSong?.events ?? []),
    [currentSong]
  );

  // Manual comb pluck
  const handleManualPluck = useCallback(
    (midiNote: number) => {
      flashNote(midiNote);
      if (dsp.enableSynth) {
        synthRef.current?.pluck(midiNote, 96);
      }
      if (dsp.enableBle && bleRef.current?.isReady()) {
        bleRef.current.pluckNote(midiNote, 96, 40);
      }
    },
    [dsp.enableBle, dsp.enableSynth, flashNote]
  );

  // Ergonomic 3-row keyboard play (Z-M = C3..B3, A-J = C4..B4, Q-Y = C5..A5)
  // Plus Space (Play/Pause) and Escape (Stop/Panic)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;

      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }

      if (e.code === 'Space') {
        e.preventDefault();
        if (isPlaying) {
          engineRef.current?.pause();
        } else {
          engineRef.current?.play();
        }
        return;
      }

      if (e.key === 'Escape') {
        e.preventDefault();
        engineRef.current?.stop();
        bleRef.current?.allNotesOff();
        return;
      }

      const midi = N20_KEY_TO_MIDI[e.key.toLowerCase()];
      if (midi !== undefined) {
        e.preventDefault();
        handleManualPluck(midi);
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleManualPluck, isPlaying]);

  // BLE Actions
  const handleBleConnect = async () => {
    try {
      setStatusMessage('Ricerca Muro Box N20 via Bluetooth LE...');
      const info = await bleRef.current?.connect();
      if (info) {
        setStatusMessage(`Connesso via BLE MIDI a: ${info.name}`);
      }
    } catch (err) {
      setStatusMessage(
        err instanceof Error ? `BLE: ${err.message}` : 'Connessione BLE annullata o fallita.'
      );
    }
  };

  const handleBleDisconnect = () => {
    engineRef.current?.stop();
    bleRef.current?.disconnect();
    setStatusMessage('Dispositivo BLE disconnesso.');
  };

  const handleBleMock = () => {
    bleRef.current?.enableMockMode();
    setStatusMessage('Modalità BLE Mock attiva (simula invio pacchetti MIDI BLE).');
  };

  const handlePanic = () => {
    engineRef.current?.stop();
    bleRef.current?.allNotesOff();
    setStatusMessage('PANIC inviato: tutte le note fermate.');
  };

  // Upload .mid or Duet Pack files (.mid + .wav/.mp3 + meta.json)
  const handleFilesUpload = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);

    let uploadedMidi: SongData | null = null;
    let metaJson: { title?: string; bpm?: number; offset_ms?: number; duet?: boolean } | null = null;

    for (const f of files) {
      if (f.name.toLowerCase().endsWith('.json')) {
        try {
          metaJson = JSON.parse(await f.text());
        } catch {
          // ignore malformed json
        }
      }
    }

    for (const f of files) {
      const lower = f.name.toLowerCase();
      if (lower.endsWith('.mid') || lower.endsWith('.midi')) {
        uploadedMidi = await parseMidiFile(f);
      } else if (lower.endsWith('.wav') || lower.endsWith('.mp3') || lower.endsWith('.ogg')) {
        await engineRef.current?.loadVocalFile(f);
        setVocalFileName(f.name);
      }
    }

    if (uploadedMidi) {
      if (metaJson) {
        if (metaJson.title) uploadedMidi.title = metaJson.title;
        if (metaJson.bpm) uploadedMidi.bpm = metaJson.bpm;
        if (typeof metaJson.offset_ms === 'number') {
          uploadedMidi.offsetMs = metaJson.offset_ms;
          setDsp((prev) => ({ ...prev, offsetMs: metaJson!.offset_ms! }));
        }
        uploadedMidi.duet = Boolean(metaJson.duet);
        uploadedMidi.source = 'duet-pack';
      }
      setSongs((prev) => [uploadedMidi!, ...prev]);
      setSelectedSongId(uploadedMidi.id);
      setStatusMessage(`Caricato "${uploadedMidi.title}" (${uploadedMidi.events.length} note).`);
    } else if (vocalFileName || files.some((f) => /\.(wav|mp3|ogg)$/i.test(f.name))) {
      setStatusMessage('Traccia vocale Duetto caricata e pronta alla sincronizzazione.');
    }
  };

  // One-click in-browser N20 adaptation for non-compliant MIDIs
  const handleAutoAdaptCurrentSong = () => {
    if (!currentSong) return;
    const { events, shift } = adaptEventsForN20(currentSong.events);
    const adaptedSong: SongData = {
      ...currentSong,
      id: `${currentSong.id}-n20-${Date.now()}`,
      title: `${currentSong.title} (Adattato N20)`,
      events,
    };
    setSongs((prev) => [adaptedSong, ...prev]);
    setSelectedSongId(adaptedSong.id);
    setStatusMessage(
      `Brano adattato al pettine N20 (trasposizione ${shift >= 0 ? `+${shift}` : shift} semitoni, ${events.length} note valide).`
    );
  };

  // Trigger a song from NFC token (real or virtual desktop disc)
  const triggerNfcToken = useCallback(
    (payload: NfcTokenPayload) => {
      setLastNfcPayload(payload);
      const match =
        songs.find((s) => s.id === String(payload.id)) ||
        songs.find((s) => s.title.toLowerCase().includes(payload.t.toLowerCase()));

      if (match) {
        setSelectedSongId(match.id);
        setStatusMessage(`Tag NFC "${payload.t}" rilevato! Avvio riproduzione...`);
        window.setTimeout(() => engineRef.current?.play(), 80);
      } else {
        setStatusMessage(
          `Tag NFC "${payload.t}" (ID ${payload.id}) letto. Carica il relativo MIDI locale o usa Cloud Open API.`
        );
      }
    },
    [songs]
  );

  const handleToggleNfcScan = async () => {
    if (nfcScanning) {
      nfcAbortRef.current?.abort();
      setNfcScanning(false);
      setStatusMessage('Scansione Web NFC interrotta.');
      return;
    }
    try {
      const controller = new AbortController();
      nfcAbortRef.current = controller;
      setNfcScanning(true);
      await startNfcScan(
        (payload) => triggerNfcToken(payload),
        (msg) => setStatusMessage(msg),
        controller.signal
      );
      setStatusMessage('Scansione Web NFC attiva: avvicina un disco/tag NTAG213/215.');
    } catch (err) {
      setNfcScanning(false);
      setStatusMessage(err instanceof Error ? err.message : 'Errore avvio Web NFC.');
    }
  };

  const handleWriteCurrentSongToNfc = async () => {
    if (!currentSong) return;
    const payload: NfcTokenPayload = {
      id: currentSong.id,
      t: currentSong.title,
      bpm: currentSong.bpm,
      duet: Boolean(vocalFileName || currentSong.duet),
    };
    try {
      await writeNfcToken(payload);
      setStatusMessage(`Tag NFC scritto con successo per "${payload.t}"!`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : 'Errore scrittura tag NFC.');
    }
  };

  // Cloud Open API actions
  const handleCloudSearch = async () => {
    const items = await apiRef.current?.searchSongs(cloudQuery);
    setCloudSongs(items ?? []);
    setCloudLog(`Trovati ${(items ?? []).length} brani (${apiConfig.mode.toUpperCase()}).`);
  };

  const handleCloudPlay = async (song: CloudSongItem) => {
    const res = await apiRef.current?.playSong(song.song_id);
    setCloudLog(res?.message ?? 'Comando inviato.');
  };

  const handleCloudStop = async () => {
    const res = await apiRef.current?.stopPlaying();
    setCloudLog(res?.message ?? 'Stop inviato.');
  };

  return (
    <div className="app-shell">
      {/* Top Header */}
      <header className="top-bar">
        <div className="brand">
          <div className="brand-icon">
            <Music size={20} />
          </div>
          <div>
            <h1>Muro Box N20</h1>
            <p>Phygital BLE MIDI · Simulatore · Unplugged Duet</p>
          </div>
        </div>

        <div className="ble-controls">
          <div className={`ble-status ble-${bleInfo.state}`}>
            <span className="status-dot" />
            <span>
              {bleInfo.state === 'connected'
                ? bleInfo.name
                : bleInfo.state === 'mock'
                  ? 'BLE Mock Attivo'
                  : 'BLE Disconnesso'}
            </span>
          </div>

          {bleInfo.state === 'disconnected' ? (
            <>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleBleConnect}
                disabled={!bleSupported}
                title={bleSupported ? 'Connetti al Muro Box N20 via Web Bluetooth' : 'Richiede Chrome/Edge'}
              >
                <Bluetooth size={16} /> Connetti N20
              </button>
              <button type="button" className="btn btn-ghost" onClick={handleBleMock}>
                Mock BLE
              </button>
            </>
          ) : (
            <button type="button" className="btn btn-ghost" onClick={handleBleDisconnect}>
              <BluetoothOff size={16} /> Disconnetti
            </button>
          )}

          <button type="button" className="btn btn-danger" onClick={handlePanic} title="All Notes Off">
            <ShieldAlert size={16} /> Panic
          </button>
        </div>
      </header>

      {/* Status ticker */}
      <div className="status-banner">{statusMessage}</div>

      {/* Interactive 20-Tine Comb */}
      <CombVisualizer activeNotes={activeNotes} onPluckNote={handleManualPluck} />

      {/* Navigation Tabs */}
      <nav className="tabs">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'player' ? 'tab-active' : ''}`}
          onClick={() => setActiveTab('player')}
        >
          <Sliders size={16} /> MIDI & Duet Player
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'nfc' ? 'tab-active' : ''}`}
          onClick={() => setActiveTab('nfc')}
        >
          <Disc3 size={16} /> Phygital NFC Jukebox
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'cloud' ? 'tab-active' : ''}`}
          onClick={() => setActiveTab('cloud')}
        >
          <Cloud size={16} /> Open API (Mock / Worker)
        </button>
      </nav>

      {/* TAB 1: MIDI & DUET PLAYER */}
      {activeTab === 'player' && (
        <div className="grid-2">
          {/* Left column: Library, Upload, Validation & Transport */}
          <section className="panel">
            <div className="panel-header">
              <h2>Libreria MIDI & Duet Pack</h2>
              <label className="btn btn-secondary upload-btn">
                <Upload size={15} /> Carica .mid / Duet Pack
                <input
                  type="file"
                  multiple
                  accept=".mid,.midi,.wav,.mp3,.ogg,.json"
                  onChange={(e) => void handleFilesUpload(e.target.files)}
                  hidden
                />
              </label>
            </div>

            <div className="song-list">
              {songs.map((song) => (
                <button
                  key={song.id}
                  type="button"
                  className={`song-item ${song.id === currentSong?.id ? 'song-selected' : ''}`}
                  onClick={() => setSelectedSongId(song.id)}
                >
                  <div>
                    <div className="song-title">{song.title}</div>
                    <div className="song-meta">
                      {song.bpm} BPM · {song.events.length} note · {formatTime(song.durationMs)}
                    </div>
                  </div>
                  <span className="pill">{song.source}</span>
                </button>
              ))}
            </div>

            {/* N20 Mechanical Validator Card */}
            <div className={`validator-box ${validation.isValid ? 'val-pass' : 'val-fail'}`}>
              <div className="validator-head">
                <span className="validator-title">
                  {validation.isValid ? (
                    <>
                      <CheckCircle2 size={16} /> Validatore N20: PASS (Pronto per Muro Box)
                    </>
                  ) : (
                    <>
                      <ShieldAlert size={16} /> Validatore N20: Richiede adattamento
                    </>
                  )}
                </span>
                {!validation.isValid && (
                  <button
                    type="button"
                    className="btn btn-amber btn-sm"
                    onClick={handleAutoAdaptCurrentSong}
                  >
                    <Wand2 size={14} /> Adatta a N20
                  </button>
                )}
              </div>
              <div className="validator-metrics">
                <span>Note valide: {validation.validN20Notes}/{validation.totalNotes}</span>
                <span>Fuori range: {validation.outOfRangeCount}</span>
                <span>Alterate (#/b): {validation.nonDiatonicCount}</span>
                <span>Collisioni lamella: {validation.sameTineCollisions}</span>
                <span>Polifonia max: {validation.maxPolyphony}</span>
              </div>
            </div>

            {/* Playback Transport */}
            <div className="transport">
              <div className="transport-buttons">
                {!isPlaying ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => engineRef.current?.play()}
                  >
                    <Play size={16} /> Play
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-amber"
                    onClick={() => engineRef.current?.pause()}
                  >
                    <Pause size={16} /> Pausa
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => engineRef.current?.stop()}
                >
                  <Square size={15} /> Stop
                </button>

                <label className="toggle-chip">
                  <input
                    type="checkbox"
                    checked={dsp.enableSynth}
                    onChange={(e) => setDsp((p) => ({ ...p, enableSynth: e.target.checked }))}
                  />
                  Simulatore Audio
                </label>
                <label className="toggle-chip">
                  <input
                    type="checkbox"
                    checked={dsp.enableBle}
                    onChange={(e) => setDsp((p) => ({ ...p, enableBle: e.target.checked }))}
                  />
                  Output BLE N20
                </label>
              </div>

              <div className="seek-row">
                <span>{formatTime(positionMs)}</span>
                <input
                  type="range"
                  min={0}
                  max={Math.max(1000, currentSong?.durationMs ?? 1000)}
                  value={positionMs}
                  onChange={(e) => engineRef.current?.seek(Number(e.target.value))}
                />
                <span>{formatTime(currentSong?.durationMs ?? 0)}</span>
              </div>

              <div className="slider-row">
                <label>
                  Velocità: <strong>{Math.round(dsp.speedMultiplier * 100)}%</strong> (
                  {Math.round((currentSong?.bpm ?? 100) * dsp.speedMultiplier)} BPM)
                </label>
                <input
                  type="range"
                  min={0.5}
                  max={1.5}
                  step={0.05}
                  value={dsp.speedMultiplier}
                  onChange={(e) =>
                    setDsp((p) => ({ ...p, speedMultiplier: Number(e.target.value) }))
                  }
                />
              </div>
            </div>
          </section>

          {/* Right column: Unplugged Duet Vocal DSP Chain */}
          <section className="panel">
            <div className="panel-header">
              <h2>
                <Mic size={18} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                Unplugged Duet Mixer (Fase 3)
              </h2>
              <label className="btn btn-secondary upload-btn">
                <Upload size={15} /> Carica Voce (.wav/.mp3)
                <input
                  type="file"
                  accept=".wav,.mp3,.ogg"
                  onChange={(e) => void handleFilesUpload(e.target.files)}
                  hidden
                />
              </label>
            </div>

            <div className="vocal-status-box">
              {vocalFileName ? (
                <div className="vocal-loaded">
                  <span>Traccia vocale: <strong>{vocalFileName}</strong></span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      engineRef.current?.clearVocal();
                      setVocalFileName(null);
                    }}
                  >
                    Rimuovi
                  </button>
                </div>
              ) : (
                <p className="muted">
                  Nessuna traccia vocale caricata. Genera uno stem con <code>pipeline/cli.py convert</code> o
                  carica un file <code>vocals.wav</code> per sincronizzarlo col pettine N20.
                </p>
              )}
            </div>

            <div className="dsp-controls">
              <div className="slider-row">
                <label>
                  Sync Offset Voce ↔ Muro Box: <strong>{dsp.offsetMs > 0 ? `+${dsp.offsetMs}` : dsp.offsetMs} ms</strong>
                </label>
                <input
                  type="range"
                  min={-500}
                  max={500}
                  step={5}
                  value={dsp.offsetMs}
                  onChange={(e) => setDsp((p) => ({ ...p, offsetMs: Number(e.target.value) }))}
                />
                <span className="hint">Compensa latenza BLE / scatto meccanico rispetto agli speaker</span>
              </div>

              <div className="slider-row">
                <label>
                  <Volume2 size={14} style={{ verticalAlign: 'middle' }} /> Volume Carillon (Simulatore):{' '}
                  <strong>{Math.round(dsp.synthVolume * 100)}%</strong>
                </label>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.02}
                  value={dsp.synthVolume}
                  onChange={(e) => setDsp((p) => ({ ...p, synthVolume: Number(e.target.value) }))}
                />
              </div>

              <div className="slider-row">
                <label>
                  Volume Voce Duetto: <strong>{Math.round(dsp.vocalVolume * 100)}%</strong>
                </label>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.02}
                  value={dsp.vocalVolume}
                  onChange={(e) => setDsp((p) => ({ ...p, vocalVolume: Number(e.target.value) }))}
                />
              </div>

              <div className="slider-row">
                <label>
                  EQ Sottrattivo (400–600 Hz): <strong>{dsp.eqCutDb.toFixed(1)} dB</strong>
                </label>
                <input
                  type="range"
                  min={-12}
                  max={0}
                  step={0.5}
                  value={dsp.eqCutDb}
                  onChange={(e) => setDsp((p) => ({ ...p, eqCutDb: Number(e.target.value) }))}
                />
                <span className="hint">Lascia spazio acustico alle frequenze fondamentali del pettine metallico</span>
              </div>

              <div className="slider-row">
                <label>
                  Riverbero Stanza / Loudbox: <strong>{Math.round(dsp.reverbMix * 100)}%</strong>
                </label>
                <input
                  type="range"
                  min={0}
                  max={0.6}
                  step={0.02}
                  value={dsp.reverbMix}
                  onChange={(e) => setDsp((p) => ({ ...p, reverbMix: Number(e.target.value) }))}
                />
              </div>

              <label className="toggle-chip" style={{ marginTop: 8 }}>
                <input
                  type="checkbox"
                  checked={dsp.compressorEnabled}
                  onChange={(e) => setDsp((p) => ({ ...p, compressorEnabled: e.target.checked }))}
                />
                Compressore Ottico Voce (2.5:1 soft-knee)
              </label>
            </div>
          </section>
        </div>
      )}

      {/* TAB 2: PHYGITAL NFC JUKEBOX */}
      {activeTab === 'nfc' && (
        <div className="grid-2">
          <section className="panel">
            <div className="panel-header">
              <h2>
                <Radio size={18} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                Web NFC Hardware (Android Chrome)
              </h2>
              <span className={`pill ${nfcSupported ? 'pill-green' : ''}`}>
                {nfcSupported ? 'Web NFC Supportato' : 'Solo Chrome Android HTTPS'}
              </span>
            </div>

            <p className="muted">
              Legge e scrive payload JSON NDEF (<code>{`{"id", "t", "bpm", "duet"}`}</code>) su tag NTAG213/215
              integrati nei dischi 3D.
            </p>

            <div className="transport-buttons" style={{ marginTop: 14 }}>
              <button
                type="button"
                className={`btn ${nfcScanning ? 'btn-amber' : 'btn-primary'}`}
                onClick={() => void handleToggleNfcScan()}
                disabled={!nfcSupported}
              >
                <Radio size={16} /> {nfcScanning ? 'Ferma Scansione NFC' : 'Avvia Scansione NFC'}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => void handleWriteCurrentSongToNfc()}
                disabled={!nfcSupported}
              >
                Scrivi Brano Corrente su Tag
              </button>
            </div>

            {lastNfcPayload && (
              <pre className="code-box">{JSON.stringify(lastNfcPayload, null, 2)}</pre>
            )}
          </section>

          <section className="panel">
            <div className="panel-header">
              <h2>Dischi Phygital Virtuali (Simulatore Desktop)</h2>
            </div>
            <p className="muted">
              Clicca su un mini-vinile per simulare l&apos;appoggio di un token NTAG213 sul lettore PN532 / smartphone.
            </p>

            <div className="vinyl-grid">
              {VIRTUAL_DESKTOP_TOKENS.map((tok) => (
                <button
                  key={String(tok.id)}
                  type="button"
                  className="vinyl-card"
                  onClick={() => triggerNfcToken(tok)}
                >
                  <div className="vinyl-disc">
                    <div className="vinyl-label">{tok.duet ? 'DUET' : 'N20'}</div>
                  </div>
                  <div className="vinyl-title">{tok.t}</div>
                  <div className="vinyl-meta">{tok.bpm} BPM</div>
                </button>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* TAB 3: CLOUD OPEN API (MOCK / CLOUDFLARE WORKER) */}
      {activeTab === 'cloud' && (
        <div className="grid-2">
          <section className="panel">
            <div className="panel-header">
              <h2>Configurazione Open API & CORS Proxy</h2>
              <span className={`pill ${apiConfig.mode === 'mock' ? 'pill-amber' : 'pill-green'}`}>
                {apiConfig.mode === 'mock' ? 'Mock Mode' : 'Live Mode'}
              </span>
            </div>

            <div className="form-stack">
              <label>
                Modalità
                <select
                  value={apiConfig.mode}
                  onChange={(e) =>
                    setApiConfig((p) => ({ ...p, mode: e.target.value as 'mock' | 'live' }))
                  }
                >
                  <option value="mock">Mock Locale (senza API Key)</option>
                  <option value="live">Live (via Vite Proxy / Cloudflare Worker)</option>
                </select>
              </label>

              <label>
                Endpoint CORS Proxy (Locale o Cloudflare Worker)
                <input
                  type="text"
                  value={apiConfig.proxyBaseUrl}
                  onChange={(e) => setApiConfig((p) => ({ ...p, proxyBaseUrl: e.target.value }))}
                  placeholder="/api/muro oppure https://murobox-cors-proxy.xxx.workers.dev/api/muro"
                />
              </label>

              <label>
                Device Serial Number (device_sn)
                <input
                  type="text"
                  value={apiConfig.deviceSn}
                  onChange={(e) => setApiConfig((p) => ({ ...p, deviceSn: e.target.value }))}
                  placeholder="N20_XXXXX"
                />
              </label>

              <label>
                Muro Box API Key (opzionale se configurata come secret nel Worker)
                <input
                  type="password"
                  value={apiConfig.apiKey}
                  onChange={(e) => setApiConfig((p) => ({ ...p, apiKey: e.target.value }))}
                  placeholder="32-char hex api-key"
                />
              </label>
            </div>
            <div className="code-box">{cloudLog}</div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <h2>Catalogo Cloud Muro Box</h2>
              <button type="button" className="btn btn-danger btn-sm" onClick={() => void handleCloudStop()}>
                Stop Device
              </button>
            </div>

            <div className="search-row">
              <input
                type="text"
                value={cloudQuery}
                onChange={(e) => setCloudQuery(e.target.value)}
                placeholder="Cerca brano (es. Clair de Lune)..."
              />
              <button type="button" className="btn btn-primary" onClick={() => void handleCloudSearch()}>
                Cerca
              </button>
            </div>

            <div className="song-list" style={{ marginTop: 12 }}>
              {cloudSongs.length === 0 ? (
                <p className="muted">Premi &quot;Cerca&quot; per interrogare il catalogo ({apiConfig.mode}).</p>
              ) : (
                cloudSongs.map((s) => (
                  <div key={s.song_id} className="song-item">
                    <div>
                      <div className="song-title">{s.title}</div>
                      <div className="song-meta">
                        {s.artist} · ID #{s.song_id} · {s.duration_sec}s
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => void handleCloudPlay(s)}
                    >
                      <Play size={14} /> Play
                    </button>
                  </div>
                ))
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

export default App;
