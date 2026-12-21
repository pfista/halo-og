const TTL_SECONDS = 90;
const HEARTBEAT_SECONDS = 30;
const MAX_GAMES = 256;
const MAX_GAMES_PER_ADDRESS = 8;
const MAX_BODY_BYTES = 4096;
const MAX_CREATES_PER_MINUTE = 12;
const MAX_READS_PER_MINUTE = 120;
const MAX_UPDATES_PER_MINUTE = 60;
const MAX_DELETES_PER_MINUTE = 30;
const MAX_RATE_BUCKETS = 4096;
const encoder = new TextEncoder();

export function normalizeAddress(raw) {
  if (typeof raw !== 'string') return 'local-test';
  let value = raw.trim().toLowerCase();
  if (!value) return 'local-test';
  if (value.startsWith('[') && value.endsWith(']')) value = value.slice(1, -1);
  const zone = value.indexOf('%');
  if (zone !== -1) value = value.slice(0, zone);
  if (!value.includes(':')) return value;

  const parts = value.split('::');
  if (parts.length > 2) return value;
  const parseSide = (side) => {
    if (!side) return [];
    const tokens = side.split(':');
    const groups = [];
    for (let i = 0; i < tokens.length; i++) {
      const token = tokens[i];
      if (i === tokens.length - 1 && token.includes('.')) {
        const octets = token.split('.');
        if (octets.length !== 4 || octets.some((o) => !/^(?:0|[1-9][0-9]{0,2})$/.test(o) || Number(o) > 255)) {
          return null;
        }
        groups.push((Number(octets[0]) << 8) | Number(octets[1]));
        groups.push((Number(octets[2]) << 8) | Number(octets[3]));
      } else {
        if (!/^[0-9a-f]{1,4}$/.test(token)) return null;
        groups.push(parseInt(token, 16));
      }
    }
    return groups;
  };
  const left = parseSide(parts[0]);
  const right = parts.length === 2 ? parseSide(parts[1]) : [];
  if (left === null || right === null) return value;
  let groups;
  if (parts.length === 2) {
    const missing = 8 - (left.length + right.length);
    if (missing < 1) return value;
    groups = [...left, ...new Array(missing).fill(0), ...right];
  } else {
    if (left.length !== 8) return value;
    groups = left;
  }
  if (groups[0] === 0 && groups[1] === 0 && groups[2] === 0 &&
      groups[3] === 0 && groups[4] === 0 && groups[5] === 0xffff) {
    return `${groups[6] >> 8}.${groups[6] & 0xff}.${groups[7] >> 8}.${groups[7] & 0xff}`;
  }
  return groups.slice(0, 4).map((g) => g.toString(16).padStart(4, '0')).join(':') + '::/64';
}

function inviteKey(invite) {
  return invite.replace(/^halo(?:-og)?:\/\/join\//, '');
}

class ApiError extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
  }
}

function json(value, status = 200, extra = {}) {
  return new Response(JSON.stringify(value), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      ...extra,
    },
  });
}

async function digest(value) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(value)));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

function randomToken() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

function text(value, name, maximum, required = true) {
  if (value === undefined && !required) return '';
  if (typeof value !== 'string' || value.length > maximum || /[^\x20-\x7e]/.test(value)) {
    throw new ApiError(400, `invalid_${name}`);
  }
  const result = value.trim();
  if (required && !result) throw new ApiError(400, `invalid_${name}`);
  return result;
}

function integer(value, name, minimum, maximum) {
  if (!Number.isInteger(value) || value < minimum || value > maximum) {
    throw new ApiError(400, `invalid_${name}`);
  }
  return value;
}

function boolean(value, name, fallback) {
  if (value === undefined) return fallback;
  if (typeof value !== 'boolean') throw new ApiError(400, `invalid_${name}`);
  return value;
}

function validateListing(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new ApiError(400, 'invalid_listing');
  // Older Halo OG clients publish halo:// until they upgrade. New clients
  // publish halo-og://; keep both listings usable during that transition.
  const invite = text(body.invite, 'invite', 79).toLowerCase();
  if (!/^halo(?:-og)?:\/\/join\/[0-9a-f]{64}$/.test(invite)) throw new ApiError(400, 'invalid_invite');
  const map = text(body.map, 'map', 32);
  if (map.length > 31 || !/^[a-zA-Z0-9_-][a-zA-Z0-9_ -]*$/.test(map) || map.endsWith(' ')) {
    throw new ApiError(400, 'invalid_map');
  }
  const maximum = integer(body.max_players, 'max_players', 1, 128);
  const platform = text(body.platform, 'platform', 16, false);
  if (platform && !['macos', 'windows', 'linux', 'android', 'ios'].includes(platform)) {
    throw new ApiError(400, 'invalid_platform');
  }
  const checksum = text(body.map_sha256, 'map_sha256', 64, false).toLowerCase();
  if (checksum && !/^[0-9a-f]{64}$/.test(checksum)) throw new ApiError(400, 'invalid_map_sha256');
  if (body.netcode !== undefined && body.netcode !== 'distributed') throw new ApiError(400, 'invalid_netcode');
  return {
    name: text(body.name, 'name', 32),
    map,
    gametype: text(body.gametype, 'gametype', 24),
    player_count: integer(body.player_count, 'player_count', 0, maximum),
    max_players: maximum,
    network_version: integer(body.network_version, 'network_version', 1, 65535),
    netcode: 'distributed',
    platform,
    build: text(body.build, 'build', 64, false),
    map_sha256: checksum,
    open: boolean(body.open, 'open', true),
    in_progress: boolean(body.in_progress, 'in_progress', false),
    has_teams: boolean(body.has_teams, 'has_teams', false),
    // Legacy hosts have no score metadata. Preserve absence rather than
    // making a missing score indistinguishable from a real zero limit.
    ...(body.score_limit === undefined ? {} : {
      score_limit: integer(body.score_limit, 'score_limit', 0, 32767),
    }),
    oddball_variant: boolean(body.oddball_variant, 'oddball_variant', false),
    invite,
  };
}

// OG Map V1 is a bounded list of placements from an installed map. The game
// must still check the exact cache, catalog, collision space and object budget.
async function validateForgeLayout(encoded) {
  const invalid = () => new ApiError(400, 'invalid_forge_layout');
  if (typeof encoded !== 'string' || encoded.length > 3512) throw invalid();
  let binary;
  try { binary = atob(encoded); } catch { throw invalid(); }
  if (binary.length < 92 || binary.slice(0, 6) !== 'OGMP\x01\x00' || btoa(binary) !== encoded) throw invalid();
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
  if (bytes[6] > 128 || bytes[7] || bytes.length !== 72 + 20 * bytes[6]) throw invalid();
  const view = new DataView(bytes.buffer);
  for (let pos = 40; pos < bytes.length - 32; pos += 20) {
    for (let axis = 0; axis < 12; axis += 4) {
      if (Math.abs(view.getInt32(pos + axis, true)) > 5000 * 256) throw invalid();
    }
    const mode = bytes[pos + 14], seconds = bytes[pos + 15];
    if (mode > 5 || seconds > 180 || seconds % 15 || bytes[pos + 16] >= 24 ||
        bytes[pos + 17] >= 24 || bytes[pos + 18] >= 24 || bytes[pos + 19]) throw invalid();
  }
  const checksum = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes.subarray(0, -32)));
  if (!checksum.every((byte, i) => byte === bytes[bytes.length - 32 + i])) throw invalid();
  return encoded;
}

async function readListing(request) {
  if (request.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
    throw new ApiError(415, 'json_required');
  }
  if (Number(request.headers.get('Content-Length')) > MAX_BODY_BYTES) throw new ApiError(413, 'listing_too_large');
  if (!request.body) throw new ApiError(400, 'invalid_json');
  const reader = request.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader.cancel();
      throw new ApiError(413, 'listing_too_large');
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  let body;
  try { body = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes)); }
  catch { throw new ApiError(400, 'invalid_json'); }
  const listing = validateListing(body);
  if (body.forge_layout !== undefined) {
    if (!listing.in_progress) throw new ApiError(400, 'forge_requires_active_game');
    listing.forge_layout = await validateForgeLayout(body.forge_layout);
  }
  return listing;
}

export default {
  async fetch(request, env) {
    try {
      const url = new URL(request.url);
      if (request.method === 'GET' && url.pathname === '/') {
        return json({
          service: 'Halo OG game directory',
          api_version: 1,
          games: '/v1/games',
          health: '/health',
          heartbeat_seconds: HEARTBEAT_SECONDS,
          expiry_seconds: TTL_SECONDS,
          transport: 'direct-p2p',
          client_integration: 'native-desktop-source',
        });
      }
      if (!/^\/(?:health|v1\/games(?:\/[0-9a-f-]{36}(?:\/forge)?)?)$/.test(url.pathname)) {
        throw new ApiError(404, 'not_found');
      }
      // Only the Cloudflare edge's address header is used; the DO is private.
      // Hash IPv6 /64 prefixes so interface-ID rotation cannot bypass quotas.
      const headers = new Headers(request.headers);
      headers.set('X-Directory-Address', await digest(normalizeAddress(request.headers.get('CF-Connecting-IP') || 'local-test')));
      const forwarded = new Request(request, {headers});
      return await env.DIRECTORY.get(env.DIRECTORY.idFromName('public-games-v1')).fetch(forwarded);
    } catch (error) {
      return json({error: error instanceof ApiError ? error.message : 'service_unavailable'},
        error instanceof ApiError ? error.status : 503);
    }
  },
};

export class GameDirectory {
  constructor(ctx) {
    this.ctx = ctx;
    this.sql = ctx.storage.sql;
    this.rateLimits = new Map();
    this.sql.exec(`CREATE TABLE IF NOT EXISTS games (
      id TEXT PRIMARY KEY, lease_hash TEXT NOT NULL, address_hash TEXT NOT NULL,
      listing TEXT NOT NULL, expires_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
      invite_key TEXT NOT NULL DEFAULT ''
    )`);
    const columns = this.sql.exec('PRAGMA table_info(games)').toArray().map((col) => col.name);
    if (!columns.includes('invite_key')) {
      this.sql.exec("ALTER TABLE games ADD COLUMN invite_key TEXT NOT NULL DEFAULT ''");
    }
    for (const row of this.sql.exec("SELECT id, listing FROM games WHERE invite_key = ''").toArray()) {
      try {
        const parsed = JSON.parse(row.listing);
        if (typeof parsed?.invite === 'string') {
          this.sql.exec('UPDATE games SET invite_key = ? WHERE id = ?', inviteKey(parsed.invite), row.id);
        }
      } catch {}
    }
    this.sql.exec('CREATE INDEX IF NOT EXISTS games_expiry ON games(expires_at)');
    this.sql.exec('CREATE INDEX IF NOT EXISTS games_invite ON games(invite_key)');
    this.sql.exec(`CREATE TABLE IF NOT EXISTS registrations (
      address_hash TEXT PRIMARY KEY, minute INTEGER NOT NULL, count INTEGER NOT NULL
    )`);
  }

  checkRateLimit(bucket, address, limit, now) {
    const minute = Math.floor(now / 60000);
    if (this.rateLimits.size >= MAX_RATE_BUCKETS) {
      for (const [key, entry] of this.rateLimits) {
        if (entry.minute < minute) this.rateLimits.delete(key);
      }
      if (this.rateLimits.size >= MAX_RATE_BUCKETS) this.rateLimits.clear();
    }
    const key = `${bucket}:${address}`;
    const entry = this.rateLimits.get(key);
    if (entry && entry.minute === minute) {
      if (entry.count >= limit) throw new ApiError(429, `${bucket}_rate_limited`);
      entry.count++;
    } else {
      this.rateLimits.set(key, {minute, count: 1});
    }
  }

  cleanup(now) {
    const cutoff = Math.floor(now / 60000) - 1;
    this.sql.exec('DELETE FROM games WHERE expires_at <= ?', now);
    this.sql.exec('DELETE FROM registrations WHERE minute < ?', cutoff);
    for (const [key, entry] of this.rateLimits) {
      if (entry.minute < cutoff) this.rateLimits.delete(key);
    }
  }

  async alarm() {
    this.cleanup(Date.now());
    const next = this.sql.exec('SELECT MIN(expires_at) AS next FROM games').one().next;
    if (next !== null) await this.ctx.storage.setAlarm(next);
  }

  async fetch(request) {
    try {
      const url = new URL(request.url);
      const now = Date.now();
      const address = request.headers.get('X-Directory-Address');
      if (request.method === 'GET' && url.pathname === '/health') {
        const active = this.sql.exec('SELECT COUNT(*) AS count FROM games WHERE expires_at > ?', now).one().count;
        return json({ok: true, service: 'halo-og-directory', api_version: 1, active_games: active});
      }
      const download = /^\/v1\/games\/([0-9a-f-]{36})\/forge$/.exec(url.pathname);
      if (request.method === 'GET' && download) {
        this.checkRateLimit('read', address, MAX_READS_PER_MINUTE, now);
        const row = this.sql.exec('SELECT listing FROM games WHERE id = ? AND expires_at > ?', download[1], now).toArray()[0];
        const encoded = row && JSON.parse(row.listing).forge_layout;
        if (!encoded) throw new ApiError(404, 'layout_unavailable');
        return new Response(Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0)), {
          headers: {'Content-Type': 'application/octet-stream', 'Content-Disposition': 'attachment; filename="layout.ogmap"',
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Access-Control-Allow-Origin': '*'},
        });
      }
      if (request.method === 'GET' && url.pathname === '/v1/games') {
        this.checkRateLimit('read', address, MAX_READS_PER_MINUTE, now);
        const version = url.searchParams.get('network_version');
        const inviteScheme = url.searchParams.get('invite_scheme') || 'halo';
        if (!['halo', 'halo-og'].includes(inviteScheme)) throw new ApiError(400, 'invalid_invite_scheme');
        if (version !== null && !/^[1-9][0-9]{0,4}$/.test(version)) throw new ApiError(400, 'invalid_network_version');
        if (version !== null && Number(version) > 65535) throw new ApiError(400, 'invalid_network_version');
        // Reads must remain fresh even if an expiry alarm is delayed, without
        // performing cleanup writes for every browser refresh.
        const byInvite = new Map();
        for (const row of this.sql.exec('SELECT id, listing, expires_at, updated_at FROM games WHERE expires_at > ?', now).toArray()) {
          const listing = JSON.parse(row.listing);
          if (listing.forge_layout) {
            delete listing.forge_layout;
            listing.forge_download = '/v1/games/' + row.id + '/forge';
          }
          const key = inviteKey(listing.invite);
          const previous = byInvite.get(key);
          if (previous && previous.updated_at >= row.updated_at) continue;
          byInvite.set(key, {row, listing});
        }
        const games = Array.from(byInvite.values())
          .map(({row, listing}) => {
            // Existing clients cannot parse the longer scheme. Serve their
            // original format unless a new client requests Halo OG links.
            return {id: row.id, ...listing,
              invite: listing.invite.replace(/^halo(?:-og)?:/, inviteScheme + ':'),
              expires_at: Math.floor(row.expires_at / 1000), updated_at: Math.floor(row.updated_at / 1000)};
          })
          .filter((game) => version === null || game.network_version === Number(version))
          .sort((a, b) => b.player_count - a.player_count || a.name.localeCompare(b.name));
        return json({api_version: 1, server_time: Math.floor(now / 1000), games}, 200, {
          'Access-Control-Allow-Origin': '*',
          'Cache-Control': 'public, max-age=2, s-maxage=3',
          'CDN-Cache-Control': 'public, max-age=3',
        });
      }
      if (request.method === 'POST' && url.pathname === '/v1/games') {
        const listing = await readListing(request);
        const key = inviteKey(listing.invite);
        const token = randomToken();
        const tokenHash = await digest(token);
        const id = crypto.randomUUID();
        const expires = now + TTL_SECONDS * 1000;
        // Synchronous transaction: simultaneous requests cannot bypass quotas
        // or create duplicate rows for the same invite.
        this.ctx.storage.transactionSync(() => {
          this.cleanup(now);
          const existing = this.sql.exec('SELECT id, address_hash FROM games WHERE invite_key = ?', key).toArray();
          if (existing.some((row) => row.address_hash !== address)) {
            throw new ApiError(409, 'duplicate_invite');
          }
          const replacing = existing.length;
          const count = this.sql.exec('SELECT COUNT(*) AS count FROM games').one().count - replacing;
          const owned = this.sql.exec('SELECT COUNT(*) AS count FROM games WHERE address_hash = ?', address).one().count - replacing;
          if (count >= MAX_GAMES) throw new ApiError(503, 'directory_full');
          if (owned >= MAX_GAMES_PER_ADDRESS) throw new ApiError(429, 'too_many_hosted_games');
          const minute = Math.floor(now / 60000);
          const rate = this.sql.exec('SELECT minute, count FROM registrations WHERE address_hash = ?', address).toArray()[0];
          if (rate?.minute === minute && rate.count >= MAX_CREATES_PER_MINUTE) throw new ApiError(429, 'registration_rate_limited');
          this.sql.exec('INSERT OR REPLACE INTO registrations VALUES (?, ?, ?)', address, minute,
            rate?.minute === minute ? rate.count + 1 : 1);
          if (replacing) {
            this.sql.exec('DELETE FROM games WHERE invite_key = ? AND address_hash = ?', key, address);
          }
          this.sql.exec(
            'INSERT INTO games (id, lease_hash, address_hash, listing, expires_at, updated_at, invite_key) VALUES (?, ?, ?, ?, ?, ?, ?)',
            id, tokenHash, address, JSON.stringify(listing), expires, now, key);
        });
        const alarm = await this.ctx.storage.getAlarm();
        if (alarm === null || alarm > expires) await this.ctx.storage.setAlarm(expires);
        return json({id, lease_token: token, expires_at: Math.floor(expires / 1000),
          heartbeat_seconds: HEARTBEAT_SECONDS}, 201);
      }
      const match = /^\/v1\/games\/([0-9a-f-]{36})$/.exec(url.pathname);
      if (match && ['PUT', 'DELETE'].includes(request.method)) {
        this.checkRateLimit(request.method === 'PUT' ? 'update' : 'delete', address,
          request.method === 'PUT' ? MAX_UPDATES_PER_MINUTE : MAX_DELETES_PER_MINUTE, now);
        const token = request.headers.get('Authorization')?.match(/^Bearer ([0-9a-f]{64})$/)?.[1];
        if (!token) throw new ApiError(401, 'lease_required');
        const hash = await digest(token);
        const row = this.sql.exec('SELECT * FROM games WHERE id = ?', match[1]).toArray()[0];
        if (!row || row.expires_at <= Date.now()) throw new ApiError(404, 'game_expired');
        if (row.lease_hash !== hash) throw new ApiError(403, 'invalid_lease');
        if (request.method === 'DELETE') {
          this.sql.exec('DELETE FROM games WHERE id = ? AND lease_hash = ?', match[1], hash);
          return new Response(null, {status: 204, headers: {'Cache-Control': 'no-store'}});
        }
        const listing = await readListing(request);
        const original = JSON.parse(row.listing);
        if (listing.invite !== original.invite) throw new ApiError(409, 'invite_change_requires_registration');
        const updated = Date.now();
        const expires = updated + TTL_SECONDS * 1000;
        // Recheck after awaiting the body, including deletion/expiry races.
        const result = this.sql.exec('UPDATE games SET listing = ?, expires_at = ?, updated_at = ? '
          + 'WHERE id = ? AND lease_hash = ? AND expires_at > ?',
          JSON.stringify(listing), expires, updated, match[1], hash, updated);
        if (result.rowsWritten === 0) throw new ApiError(404, 'game_expired');
        return json({id: match[1], expires_at: Math.floor(expires / 1000), heartbeat_seconds: HEARTBEAT_SECONDS});
      }
      throw new ApiError(405, 'method_not_allowed');
    } catch (error) {
      return json({error: error instanceof ApiError ? error.message : 'service_unavailable'},
        error instanceof ApiError ? error.status : 503,
        error instanceof ApiError && error.status === 429 ? {'Retry-After': '30'} : {});
    }
  }
}
