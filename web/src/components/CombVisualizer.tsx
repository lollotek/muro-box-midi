import React from 'react';
import { N20_MIDI_TO_KEY, N20_NOTES, midiToName } from '../midi/n20Specs';

interface CombVisualizerProps {
  activeNotes: Set<number>;
  onPluckNote: (midiNote: number) => void;
  keyboardEnabled?: boolean;
}

export const CombVisualizer: React.FC<CombVisualizerProps> = ({
  activeNotes,
  onPluckNote,
  keyboardEnabled = true,
}) => {
  return (
    <div className="comb-card">
      <div className="comb-header">
        <div>
          <span className="comb-title">Pettine Meccanico N20</span>
          <span className="comb-subtitle">
            20 lamelle diatoniche · Do Maggiore (C3 – A5) · Tastiera: <strong>Z–M</strong> (ott.3) ·{' '}
            <strong>A–J</strong> (ott.4) · <strong>Q–Y</strong> (ott.5)
          </span>
        </div>
        <span className="pill pill-amber">
          {keyboardEnabled ? 'Click + Tastiera Attiva' : 'Solo Click'}
        </span>
      </div>

      <div className="comb-chassis" role="group" aria-label="Pettine Muro Box N20">
        {N20_NOTES.map((midi, idx) => {
          const isActive = activeNotes.has(midi);
          // Realistic music-box comb geometry: bass tines (left) are longer, treble tines (right) shorter
          const heightPct = 96 - idx * 2.6;
          const label = midiToName(midi);
          const keycap = N20_MIDI_TO_KEY[midi];
          const isRootC = midi % 12 === 0;

          return (
            <button
              key={midi}
              type="button"
              className={`tine-btn ${isActive ? 'tine-active' : ''} ${isRootC ? 'tine-root' : ''}`}
              onPointerDown={() => onPluckNote(midi)}
              title={`${label} (MIDI ${midi}) — Tasto [${keycap}]`}
            >
              <span className="tine-blade" style={{ height: `${heightPct}%` }}>
                <span className="tine-tip" />
              </span>
              <span className="tine-label">{label}</span>
              <kbd className="tine-keycap">{keycap}</kbd>
            </button>
          );
        })}
      </div>
    </div>
  );
};
