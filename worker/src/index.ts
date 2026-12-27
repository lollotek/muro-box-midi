/**
 * Cloudflare Worker CORS Gateway for Muro Box Open API
 *
 * Forwards requests from Cloudflare Pages SPA to https://api.murobox.com/muro_api/v1/...
 * Supports either:
 *   1. Secret `MUROBOX_API_KEY` stored in Cloudflare Worker secrets (`wrangler secret put MUROBOX_API_KEY`)
 *   2. Client-provided `api-key` header (for personal/local testing)
 */

export interface Env {
  MUROBOX_API_BASE?: string;
  ALLOWED_ORIGIN?: string;
  MUROBOX_API_KEY?: string;
}

const ALLOWED_ROUTES = new Set([
  '/devices/play_song/',
  '/devices/play_playlist/',
  '/devices/stop_playing/',
  '/devices/device_settings/',
  '/search/songs/',
  '/search/packages/',
]);

function corsHeaders(origin: string): Record<string, string> {
  return {
    'Access-Control-Allow-Origin': origin,
    'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, api-key',
    'Access-Control-Max-Age': '86400',
  };
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const allowedOrigin = env.ALLOWED_ORIGIN || '*';
    const headers = corsHeaders(allowedOrigin);

    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers });
    }

    const url = new URL(request.url);
    const routePath = url.pathname.replace(/^\/api\/muro/, '');
    const normalizedPath = routePath.endsWith('/') ? routePath : `${routePath}/`;

    if (!ALLOWED_ROUTES.has(normalizedPath)) {
      return new Response(
        JSON.stringify({ status: false, message: `Unsupported route: ${normalizedPath}` }),
        { status: 404, headers: { ...headers, 'Content-Type': 'application/json' } }
      );
    }

    const apiKey = env.MUROBOX_API_KEY || request.headers.get('api-key') || '';
    if (!apiKey) {
      return new Response(
        JSON.stringify({ status: false, message: 'Missing api-key header or MUROBOX_API_KEY secret' }),
        { status: 401, headers: { ...headers, 'Content-Type': 'application/json' } }
      );
    }

    const base = (env.MUROBOX_API_BASE || 'https://api.murobox.com/muro_api/v1').replace(/\/$/, '');
    const targetUrl = `${base}${normalizedPath}`;

    const upstream = await fetch(targetUrl, {
      method: request.method,
      headers: {
        'Content-Type': 'application/json',
        'api-key': apiKey,
      },
      body: request.method === 'POST' ? await request.text() : undefined,
    });

    const body = await upstream.text();
    return new Response(body, {
      status: upstream.status,
      headers: {
        ...headers,
        'Content-Type': upstream.headers.get('Content-Type') || 'application/json',
      },
    });
  },
};
