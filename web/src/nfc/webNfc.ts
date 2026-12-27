/**
 * Web NFC API wrapper (Chrome on Android, HTTPS/localhost) + Desktop Virtual Token definitions.
 * Matches Phase 4.2 & Phase 6.2 JSON NDEF payload format:
 *   { "id": 48291, "t": "Clair de Lune", "bpm": 100, "duet": true }
 */

export interface NfcTokenPayload {
  id: number | string;
  t: string;
  bpm: number;
  duet: boolean;
}

interface NDEFRecordLike {
  recordType: string;
  data?: DataView;
}

interface NDEFReadingEventLike {
  message: { records: NDEFRecordLike[] };
  serialNumber?: string;
}

interface NDEFReaderLike {
  scan: (options?: { signal?: AbortSignal }) => Promise<void>;
  write: (message: { records: Array<{ recordType: string; data: string }> }) => Promise<void>;
  onreading: ((event: NDEFReadingEventLike) => void) | null;
  onreadingerror: (() => void) | null;
}

declare global {
  interface Window {
    NDEFReader?: new () => NDEFReaderLike;
  }
}

export function isWebNfcSupported(): boolean {
  return typeof window !== 'undefined' && typeof window.NDEFReader === 'function';
}

export async function startNfcScan(
  onToken: (payload: NfcTokenPayload, serialNumber?: string) => void,
  onError?: (msg: string) => void,
  signal?: AbortSignal
): Promise<void> {
  if (!isWebNfcSupported() || !window.NDEFReader) {
    throw new Error('Web NFC disponibile solo su Chrome per Android via HTTPS.');
  }
  const reader = new window.NDEFReader();
  await reader.scan({ signal });

  reader.onreadingerror = () => {
    onError?.('Errore lettura tag NFC. Avvicina nuovamente il disco/token.');
  };

  reader.onreading = (event) => {
    const decoder = new TextDecoder();
    for (const record of event.message.records) {
      if (record.recordType === 'text' && record.data) {
        try {
          const text = decoder.decode(record.data);
          const parsed = JSON.parse(text) as NfcTokenPayload;
          if (parsed && parsed.t) {
            onToken(parsed, event.serialNumber);
            return;
          }
        } catch {
          onError?.('Il tag NFC letto non contiene un payload JSON NDEF valido.');
        }
      }
    }
  };
}

export async function writeNfcToken(payload: NfcTokenPayload): Promise<void> {
  if (!isWebNfcSupported() || !window.NDEFReader) {
    throw new Error('Scrittura Web NFC disponibile solo su Chrome per Android via HTTPS.');
  }
  const reader = new window.NDEFReader();
  await reader.write({
    records: [
      {
        recordType: 'text',
        data: JSON.stringify(payload),
      },
    ],
  });
}

export const VIRTUAL_DESKTOP_TOKENS: NfcTokenPayload[] = [
  { id: 'demo-twinkle', t: 'Twinkle Twinkle (N20 Demo)', bpm: 100, duet: false },
  { id: 'demo-clair', t: 'Clair de Lune — Arpeggio N20', bpm: 84, duet: true },
  { id: 'demo-sweep', t: 'Test 20 Lamelle (C3 -> A5)', bpm: 125, duet: false },
];
