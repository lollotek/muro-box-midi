/**
 * Web Bluetooth BLE MIDI Driver for Muro Box N20.
 *
 * Uses the standard MIDI over BLE GATT Service & Characteristic UUIDs.
 * Works on Chrome / Edge (Desktop & Android) over localhost or HTTPS.
 */

export const BLE_MIDI_SERVICE_UUID = '03b80e5a-ede8-4b33-a751-6ce34ec4c700';
export const BLE_MIDI_CHAR_UUID = '7772e5db-3868-4112-a1a9-f2669d106bf3';

export type BleConnectionState = 'disconnected' | 'connecting' | 'connected' | 'mock';

export interface BleDeviceInfo {
  name: string;
  id: string;
  state: BleConnectionState;
}

// Minimal ambient typings for Web Bluetooth API (not included in default lib.dom.d.ts)
interface BluetoothRemoteGATTCharacteristicLike {
  writeValueWithoutResponse?: (value: BufferSource | Uint8Array) => Promise<void>;
  writeValue?: (value: BufferSource | Uint8Array) => Promise<void>;
}

interface BluetoothDeviceLike {
  id: string;
  name?: string;
  gatt?: {
    connected: boolean;
    connect: () => Promise<{
      getPrimaryService: (uuid: string) => Promise<{
        getCharacteristic: (uuid: string) => Promise<BluetoothRemoteGATTCharacteristicLike>;
      }>;
    }>;
    disconnect: () => void;
  };
  addEventListener: (type: string, listener: () => void) => void;
}

interface NavigatorWithBluetooth extends Navigator {
  bluetooth?: {
    requestDevice: (options: {
      filters?: Array<{ services?: string[]; namePrefix?: string }>;
      optionalServices?: string[];
      acceptAllDevices?: boolean;
    }) => Promise<BluetoothDeviceLike>;
  };
}

/** Encode a 3-byte MIDI message into a 5-byte BLE MIDI timestamped packet. */
function encodeBleMidiPacket(status: number, data1: number, data2: number): Uint8Array {
  const ts = Date.now() & 0x1fff; // 13-bit millisecond timestamp
  const header = 0x80 | ((ts >> 7) & 0x3f);
  const tsLow = 0x80 | (ts & 0x7f);
  return new Uint8Array([header, tsLow, status & 0xff, data1 & 0x7f, data2 & 0x7f]);
}

export class BleMidiDriver {
  private device: BluetoothDeviceLike | null = null;
  private characteristic: BluetoothRemoteGATTCharacteristicLike | null = null;
  private state: BleConnectionState = 'disconnected';
  private onStateChange?: (info: BleDeviceInfo) => void;
  private writeChain: Promise<void> = Promise.resolve();

  constructor(onStateChange?: (info: BleDeviceInfo) => void) {
    this.onStateChange = onStateChange;
  }

  static isSupported(): boolean {
    return typeof navigator !== 'undefined' && Boolean((navigator as NavigatorWithBluetooth).bluetooth);
  }

  getInfo(): BleDeviceInfo {
    if (this.state === 'mock') {
      return { name: 'MUROBOX-N20 (Simulato)', id: 'mock-ble-n20', state: 'mock' };
    }
    return {
      name: this.device?.name || 'Nessun dispositivo',
      id: this.device?.id || '',
      state: this.state,
    };
  }

  isReady(): boolean {
    return this.state === 'connected' || this.state === 'mock';
  }

  private emit(): void {
    this.onStateChange?.(this.getInfo());
  }

  enableMockMode(): void {
    this.disconnect();
    this.state = 'mock';
    this.emit();
  }

  async connect(): Promise<BleDeviceInfo> {
    const bt = (navigator as NavigatorWithBluetooth).bluetooth;
    if (!bt) {
      throw new Error(
        'Web Bluetooth non supportato su questo browser. Usa Chrome o Edge su localhost/HTTPS, oppure attiva la modalità Mock BLE.'
      );
    }

    this.state = 'connecting';
    this.emit();

    try {
      const device = await bt.requestDevice({
        filters: [
          { services: [BLE_MIDI_SERVICE_UUID] },
          { namePrefix: 'MUROBOX' },
          { namePrefix: 'Muro' },
        ],
        optionalServices: [BLE_MIDI_SERVICE_UUID],
      });

      device.addEventListener('gattserverdisconnected', () => {
        this.characteristic = null;
        this.state = 'disconnected';
        this.emit();
      });

      const server = await device.gatt?.connect();
      if (!server) throw new Error('Impossibile connettersi al GATT server BLE.');

      const service = await server.getPrimaryService(BLE_MIDI_SERVICE_UUID);
      const char = await service.getCharacteristic(BLE_MIDI_CHAR_UUID);

      this.device = device;
      this.characteristic = char;
      this.state = 'connected';
      this.emit();
      return this.getInfo();
    } catch (err) {
      this.state = 'disconnected';
      this.emit();
      throw err;
    }
  }

  disconnect(): void {
    if (this.device?.gatt?.connected) {
      this.device.gatt.disconnect();
    }
    this.device = null;
    this.characteristic = null;
    this.state = 'disconnected';
    this.emit();
  }

  private enqueueWrite(packet: Uint8Array): void {
    if (this.state !== 'connected' || !this.characteristic) return;
    const char = this.characteristic;
    this.writeChain = this.writeChain
      .then(async () => {
        if (char.writeValueWithoutResponse) {
          await char.writeValueWithoutResponse(packet);
        } else if (char.writeValue) {
          await char.writeValue(packet);
        }
      })
      .catch(() => {
        // Prevent single dropped BLE frame from breaking the promise queue
      });
  }

  sendNoteOn(note: number, velocity = 96, channel = 0): void {
    if (!this.isReady()) return;
    const status = 0x90 | (channel & 0x0f);
    this.enqueueWrite(encodeBleMidiPacket(status, note, velocity));
  }

  sendNoteOff(note: number, channel = 0): void {
    if (!this.isReady()) return;
    const status = 0x80 | (channel & 0x0f);
    this.enqueueWrite(encodeBleMidiPacket(status, note, 0));
  }

  /** Trigger a short mechanical impulse (Note On + automatic Note Off after ~40 ms). */
  pluckNote(note: number, velocity = 96, impulseMs = 40): void {
    this.sendNoteOn(note, velocity);
    window.setTimeout(() => this.sendNoteOff(note), impulseMs);
  }

  /** Panic: send MIDI CC 123 (All Notes Off) to halt any hanging notes. */
  allNotesOff(channel = 0): void {
    if (!this.isReady()) return;
    const status = 0xb0 | (channel & 0x0f);
    this.enqueueWrite(encodeBleMidiPacket(status, 123, 0));
  }
}
