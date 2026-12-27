/**
 * Muro Box Open API Client (Phase 4.3 & Phase 5A)
 *
 * Supports:
 *  - Mock Mode (default while api-key / device_sn are not yet configured)
 *  - Live Mode via local Vite proxy (/api/muro) or deployed Cloudflare Worker URL
 */

export interface OpenApiConfig {
  mode: 'mock' | 'live';
  proxyBaseUrl: string; // e.g. "/api/muro" or "https://murobox-cors-proxy.<user>.workers.dev/api/muro"
  apiKey: string;
  deviceSn: string;
}

export interface CloudSongItem {
  song_id: number;
  title: string;
  artist: string;
  duration_sec: number;
}

export interface ApiResponse {
  status: boolean;
  message: string;
  data?: unknown;
}

const MOCK_CATALOG: CloudSongItem[] = [
  { song_id: 48291, title: 'Clair de Lune', artist: 'Claude Debussy', duration_sec: 142 },
  { song_id: 10422, title: 'Twinkle Twinkle Little Star', artist: 'Traditional', duration_sec: 54 },
  { song_id: 33901, title: 'Merry-Go-Round of Life', artist: 'Joe Hisaishi', duration_sec: 165 },
  { song_id: 51204, title: 'Gymnopédie No. 1', artist: 'Erik Satie', duration_sec: 180 },
];

export class MuroBoxOpenApiClient {
  private config: OpenApiConfig;

  constructor(config: OpenApiConfig) {
    this.config = config;
  }

  updateConfig(config: OpenApiConfig): void {
    this.config = config;
  }

  private async post(route: string, body: Record<string, unknown>): Promise<ApiResponse> {
    if (this.config.mode === 'mock') {
      await new Promise((r) => setTimeout(r, 180));
      return {
        status: true,
        message: `[MOCK] POST ${route} -> OK (${JSON.stringify(body)})`,
      };
    }

    const base = this.config.proxyBaseUrl.replace(/\/$/, '');
    const res = await fetch(`${base}${route}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(this.config.apiKey ? { 'api-key': this.config.apiKey } : {}),
      },
      body: JSON.stringify(body),
    });
    const json = (await res.json()) as ApiResponse;
    return json;
  }

  async searchSongs(keyword: string): Promise<CloudSongItem[]> {
    if (this.config.mode === 'mock') {
      await new Promise((r) => setTimeout(r, 140));
      const q = keyword.trim().toLowerCase();
      if (!q) return MOCK_CATALOG;
      return MOCK_CATALOG.filter(
        (s) => s.title.toLowerCase().includes(q) || s.artist.toLowerCase().includes(q)
      );
    }

    const res = await this.post('/search/songs/', { keyword, page: 1 });
    if (Array.isArray(res.data)) {
      return res.data as CloudSongItem[];
    }
    return [];
  }

  async playSong(songId: number | string): Promise<ApiResponse> {
    return this.post('/devices/play_song/', {
      device_sn: this.config.deviceSn || 'N20_MOCK_0001',
      song_id: songId,
    });
  }

  async stopPlaying(): Promise<ApiResponse> {
    return this.post('/devices/stop_playing/', {
      device_sn: this.config.deviceSn || 'N20_MOCK_0001',
    });
  }
}
