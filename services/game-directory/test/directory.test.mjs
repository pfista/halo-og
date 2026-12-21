import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {test} from 'node:test';
import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';

const listing = {
  name: 'Directory test', map: 'downrush', gametype: 'Slayer',
  invite: 'halo-og://join/' + 'a'.repeat(64),
  player_count: 1, max_players: 16, network_version: 11,
  platform: 'macos', build: 'directory-test',
};

async function setup(t, {inspectStorage = false} = {}) {
  const scriptPath = fileURLToPath(new URL('../worker.mjs', import.meta.url));
  const mf = new Miniflare({
    ...(inspectStorage ? {
      // This fixture exists only in Miniflare; production has no inspection API.
      modules: [{
        type: 'ESModule',
        path: fileURLToPath(new URL('../test-worker.mjs', import.meta.url)),
        contents: `
          import worker, {GameDirectory as Directory} from './worker.mjs';
          // Keep minute-based quota assertions independent of the wall clock.
          const fixtureTime = Date.now();
          Date.now = () => fixtureTime;
          export default worker;
          export class GameDirectory extends Directory {
            async fetch(request) {
              if (new URL(request.url).pathname === '/__test/sql') {
                const {query, bindings} = await request.json();
                return Response.json(this.sql.exec(query, ...bindings).toArray());
              }
              return super.fetch(request);
            }
          }
        `,
      }, {type: 'ESModule', path: scriptPath}],
    } : {modules: true, scriptPath}),
    compatibilityDate: '2026-07-30',
    durableObjects: {DIRECTORY: {className: 'GameDirectory', useSQLite: true}},
  });
  t.after(() => mf.dispose());
  const request = (path, method = 'GET', body, token, address = '192.0.2.1') => {
    const headers = {'CF-Connecting-IP': address};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (token) headers.Authorization = `Bearer ${token}`;
    return mf.dispatchFetch('https://games.oghalo.com' + path, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
    });
  };
  let storage;
  if (inspectStorage) {
    const namespace = await mf.getDurableObjectNamespace('DIRECTORY');
    const directory = namespace.get(namespace.idFromName('public-games-v1'));
    storage = {async exec(query, ...bindings) {
      const response = await directory.fetch('https://directory.invalid/__test/sql', {
        method: 'POST', body: JSON.stringify({query, bindings}),
      });
      assert.equal(response.status, 200);
      return response.json();
    }};
  }
  return {mf, request, storage};
}

test('public Forge downloads live only with the game and stay out of list responses', async (t) => {
  const {request, storage} = await setup(t, {inspectStorage: true});
  const payload = Buffer.alloc(40 + 20 * 128);
  payload.write('OGMP');
  payload[4] = 1;
  payload[6] = 128;
  payload.writeInt32LE(-2352, 40);
  payload[54] = 5;
  payload[55] = 180;
  const encode = () => Buffer.concat([payload, createHash('sha256').update(payload).digest()]);
  const data = encode();
  const body = {...listing, in_progress: true, forge_layout: data.toString('base64')};
  const created = await request('/v1/games', 'POST', body);
  assert.equal(created.status, 201);
  const {id, lease_token: lease} = await created.json();
  const url = '/v1/games/' + id;
  const game = (await (await request('/v1/games')).json()).games[0];
  assert.equal(game.forge_download, url + '/forge');
  assert.equal(game.forge_layout, undefined);
  const file = await request(game.forge_download);
  assert.equal(file.status, 200);
  assert.match(file.headers.get('Content-Disposition'), /\.ogmap"/);
  assert.deepEqual(Buffer.from(await file.arrayBuffer()), data);
  assert.equal((await request(url, 'PUT', body, 'b'.repeat(64))).status, 403);
  assert.equal((await request(url, 'PUT', {...body, in_progress: false}, lease)).status, 400);
  for (const [index, invalid] of [[54, 6], [55, 31], [55, 195], [56, 24], [59, 1]]) {
    const saved = payload[index];
    payload[index] = invalid;
    assert.equal((await request(url, 'PUT', {...body, forge_layout: encode().toString('base64')}, lease)).status, 400);
    payload[index] = saved;
  }
  for (const bad of ['garbage', 'A'.repeat(3513), data.subarray(1).toString('base64'),
    Buffer.alloc(92).toString('base64'), body.forge_layout.slice(0, -4) + 'AAAA']) {
    assert.equal((await request(url, 'PUT', {...body, forge_layout: bad}, lease)).status, 400);
  }
  assert.equal((await request(url, 'PUT', listing, lease)).status, 200);
  assert.equal((await request(game.forge_download)).status, 404);
  assert.equal((await request(url, 'PUT', body, lease)).status, 200);
  assert.equal((await request(game.forge_download)).status, 200);
  await storage.exec('UPDATE games SET expires_at = 0 WHERE id = ?', id);
  assert.equal((await request(game.forge_download)).status, 404);
});

test('register, list, update, remove; leases and addresses never appear in listings', async (t) => {
  const {request} = await setup(t);
  assert.equal((await request('/health')).status, 200);
  const created = await request('/v1/games', 'POST', listing);
  assert.equal(created.status, 201);
  const lease = await created.json();
  assert.match(lease.lease_token, /^[a-f0-9]{64}$/);
  const listed = await (await request('/v1/games?network_version=11&invite_scheme=halo-og')).json();
  assert.equal(listed.games.length, 1);
  assert.equal(listed.games[0].map, 'downrush');
  assert.equal(listed.games[0].invite, listing.invite);
  const responseText = JSON.stringify(listed);
  assert.ok(!responseText.includes(lease.lease_token));
  assert.ok(!responseText.includes('lease_hash'));
  assert.ok(!responseText.includes('address_hash'));
  assert.ok(!responseText.includes('192.0.2.1'));
  assert.equal((await (await request('/v1/games?network_version=12')).json()).games.length, 0);
  assert.equal((await request(`/v1/games/${lease.id}`, 'PUT', {...listing, player_count: 2}, lease.lease_token)).status, 200);
  assert.equal((await (await request('/v1/games')).json()).games[0].player_count, 2);
  assert.equal((await request(`/v1/games/${lease.id}`, 'DELETE', undefined, lease.lease_token)).status, 204);
  assert.equal((await (await request('/v1/games')).json()).games.length, 0);
});

test('legacy Halo OG hosts can keep their listings while clients upgrade', async (t) => {
  const {request} = await setup(t);
  const legacy = {...listing, invite: 'halo://join/' + 'b'.repeat(64)};
  const created = await request('/v1/games', 'POST', legacy);
  assert.equal(created.status, 201);
  const lease = await created.json();
  assert.equal((await request(`/v1/games/${lease.id}`, 'PUT', legacy, lease.lease_token)).status, 200);
  assert.equal((await (await request('/v1/games')).json()).games[0].invite, legacy.invite);
  assert.equal((await (await request('/v1/games?invite_scheme=halo-og')).json()).games[0].invite,
    'halo-og://join/' + 'b'.repeat(64));
  const modern = await request('/v1/games', 'POST', listing);
  assert.equal(modern.status, 201);
  const modernLease = await modern.json();
  const originalFormat = (await (await request('/v1/games')).json()).games;
  assert.equal(originalFormat.find((game) => game.id === modernLease.id).invite,
    'halo://join/' + 'a'.repeat(64));
  const modernFormat = (await (await request('/v1/games?invite_scheme=halo-og')).json()).games;
  assert.equal(modernFormat.find((game) => game.id === modernLease.id).invite, listing.invite);
  assert.equal((await request('/v1/games?invite_scheme=unrelated')).status, 400);
});

test('a different host cannot edit or delete a listing; invites are immutable', async (t) => {
  const {request} = await setup(t);
  const lease = await (await request('/v1/games', 'POST', listing)).json();
  const path = `/v1/games/${lease.id}`;
  assert.equal((await request(path, 'PUT', listing)).status, 401);
  assert.equal((await request(path, 'PUT', listing, 'b'.repeat(64))).status, 403);
  assert.equal((await request(path, 'DELETE', undefined, 'b'.repeat(64))).status, 403);
  assert.equal((await request(path, 'PUT', {...listing, invite: 'halo-og://join/' + 'c'.repeat(64)}, lease.lease_token)).status, 409);
  assert.equal((await (await request('/v1/games')).json()).games.length, 1);
});

test('custom map cache names with spaces can be advertised', async (t) => {
  const {request} = await setup(t);
  const response = await request('/v1/games', 'POST', {...listing, map: 'custom map'});
  assert.equal(response.status, 201);
  assert.equal((await (await request('/v1/games')).json()).games[0].map, 'custom map');
  for (const map of ['x'.repeat(32), '../stock'])
    assert.equal((await request('/v1/games', 'POST', {...listing, map})).status, 400);
});

test('score metadata preserves actual limits, zero, Oddball units, and legacy absence', async (t) => {
  const {request} = await setup(t);
  const lease = await (await request('/v1/games', 'POST', {...listing, score_limit: 50})).json();
  const path = `/v1/games/${lease.id}`;
  const current = async () => (await (await request('/v1/games')).json()).games[0];
  assert.equal((await current()).score_limit, 50);
  assert.equal((await request(path, 'PUT', {...listing, gametype: 'Oddball',
    score_limit: 0, oddball_variant: true}, lease.lease_token)).status, 200);
  assert.equal((await current()).score_limit, 0);
  assert.equal((await current()).oddball_variant, true);
  for (const score_limit of [-1, 32768, true, '50', null, 1.5]) {
    assert.equal((await request(path, 'PUT', {...listing, score_limit}, lease.lease_token)).status, 400);
    assert.equal((await current()).score_limit, 0);
  }
  assert.equal((await request(path, 'PUT', {...listing, oddball_variant: 1}, lease.lease_token)).status, 400);
  assert.equal((await request(path, 'PUT', listing, lease.lease_token)).status, 200);
  assert.ok(!Object.hasOwn(await current(), 'score_limit'));
  assert.equal((await current()).oddball_variant, false);
});

test('expired games disappear and their leases cannot revive them', async (t) => {
  const {request} = await setup(t);
  const lease = await (await request('/v1/games', 'POST', listing)).json();
  // Exercise the actual lease timeout and alarm in Cloudflare's runtime.
  await new Promise((resolve) => setTimeout(resolve, 91_000));
  assert.equal((await (await request('/v1/games')).json()).games.length, 0);
  assert.equal((await request(`/v1/games/${lease.id}`, 'PUT', listing, lease.lease_token)).status, 404);
});

test('reads hide expired games without cleanup writes before the alarm runs', async (t) => {
  const {request, storage} = await setup(t, {inspectStorage: true});
  const expired = await (await request('/v1/games', 'POST', listing)).json();
  const live = await (await request('/v1/games', 'POST', {
    ...listing, name: 'Live game', invite: 'halo-og://join/' + 'b'.repeat(64),
  })).json();
  const registrationMinute = (await storage.exec('SELECT minute FROM registrations'))[0].minute;
  // The registration alarm is still 90 seconds in the future. Set this lease
  // to its exact expiry boundary at the fixed fixture time, so reads cannot
  // rely on alarm cleanup or include a lease whose deadline is now.
  await storage.exec('UPDATE games SET expires_at = updated_at WHERE id = ?', expired.id);
  await storage.exec('UPDATE registrations SET minute = ?', registrationMinute - 3);

  assert.equal((await (await request('/health')).json()).active_games, 1);
  for (const path of ['/v1/games', '/v1/games?network_version=11']) {
    const response = await (await request(path)).json();
    assert.deepEqual(response.games.map((game) => game.id), [live.id]);
  }
  assert.equal((await storage.exec('SELECT COUNT(*) AS count FROM games'))[0].count, 2);
  assert.equal((await storage.exec('SELECT COUNT(*) AS count FROM registrations'))[0].count, 1);

  const path = `/v1/games/${expired.id}`;
  assert.equal((await request(path, 'PUT', listing, expired.lease_token)).status, 404);
  assert.equal((await request(path, 'DELETE', undefined, expired.lease_token)).status, 404);
  assert.equal((await storage.exec('SELECT COUNT(*) AS count FROM games'))[0].count, 2);

  // Registration still removes expired rows and stale quota accounting in its
  // transaction before checking limits and adding the new lease.
  const replacement = await request('/v1/games', 'POST', listing);
  assert.equal(replacement.status, 201);
  assert.equal((await storage.exec('SELECT COUNT(*) AS count FROM games'))[0].count, 2);
  assert.deepEqual(await storage.exec('SELECT minute, count FROM registrations'),
    [{minute: registrationMinute, count: 1}]);
});

test('invalid listings and oversized bodies are rejected', async (t) => {
  const {request} = await setup(t);
  for (const change of [
    {invite: 'https://unrelated.example/'}, {map: '../stock'}, {name: '<script>\n'},
    {invite: 'halo-og://join/' + 'a'.repeat(63)},
    {invite: 'halo-og://join/' + 'a'.repeat(65)},
    {invite: 'halo-og://join/' + 'a'.repeat(63) + 'g'},
    {player_count: 17}, {network_version: 0}, {open: 'true'},
    {map_sha256: 'bad'}, {platform: 'unknown'},
  ]) assert.equal((await request('/v1/games', 'POST', {...listing, ...change})).status, 400);
  assert.equal((await request('/v1/games', 'POST', {...listing, extra: 'x'.repeat(5000)})).status, 413);
  assert.equal((await request('/v1/games?network_version=65536')).status, 400);
  assert.equal((await (await request('/v1/games')).json()).games.length, 0);
});

test('per-address hosting quota is enforced, including concurrent registrations', async (t) => {
  const {request} = await setup(t);
  const responses = await Promise.all(Array.from({length: 12}, (_, index) =>
    request('/v1/games', 'POST', {
      ...listing, name: `Host ${index}`,
      invite: 'halo-og://join/' + index.toString(16).padStart(64, '0'),
    })));
  assert.equal(responses.filter((response) => response.status === 201).length, 8);
  assert.equal(responses.filter((response) => response.status === 429).length, 4);
  assert.equal((await request('/v1/games', 'POST', {
    ...listing, invite: 'halo-og://join/' + 'f'.repeat(64),
  }, undefined, '192.0.2.2')).status, 201);
});

test('removing listings does not reset the per-address registration rate limit', async (t) => {
  const {request} = await setup(t, {inspectStorage: true});
  for (let index = 0; index < 12; index++) {
    const created = await request('/v1/games', 'POST', listing);
    assert.equal(created.status, 201);
    const lease = await created.json();
    assert.equal((await request(`/v1/games/${lease.id}`, 'DELETE', undefined, lease.lease_token)).status, 204);
  }
  const limited = await request('/v1/games', 'POST', listing);
  assert.equal(limited.status, 429);
  assert.equal(limited.headers.get('Retry-After'), '30');
  assert.equal((await limited.json()).error, 'registration_rate_limited');
});

test('IPv6 hosts share a /64 prefix quota and IPv4-mapped IPv6 collapses to IPv4', async (t) => {
  const {request} = await setup(t);
  // 8 hosts rotating the low 64 bits of the same /64 fill the quota; the 9th is rejected.
  for (let index = 0; index < 8; index++) {
    const address = `2001:db8:0:1::${(index + 1).toString(16)}`;
    const response = await request('/v1/games', 'POST', {
      ...listing, name: `V6 ${index}`,
      invite: 'halo-og://join/' + (0x100 + index).toString(16).padStart(64, '0'),
    }, undefined, address);
    assert.equal(response.status, 201);
  }
  const blocked = await request('/v1/games', 'POST', {
    ...listing, name: 'V6 9th',
    invite: 'halo-og://join/' + '9'.repeat(64),
  }, undefined, '2001:0db8:0000:0001:abcd:ef01:2345:6789');
  assert.equal(blocked.status, 429);
  assert.equal((await blocked.json()).error, 'too_many_hosted_games');
  // A distinct /64 prefix still has its own quota.
  const otherPrefix = await request('/v1/games', 'POST', {
    ...listing, name: 'V6 Other',
    invite: 'halo-og://join/' + '8'.repeat(64),
  }, undefined, '2001:db8:0:2::1');
  assert.equal(otherPrefix.status, 201);
  // IPv4-mapped IPv6 shares the IPv4 bucket.
  for (let index = 0; index < 8; index++) {
    assert.equal((await request('/v1/games', 'POST', {
      ...listing, name: `V4 ${index}`,
      invite: 'halo-og://join/' + (0x200 + index).toString(16).padStart(64, '0'),
    }, undefined, '198.51.100.7')).status, 201);
  }
  const mappedBlocked = await request('/v1/games', 'POST', {
    ...listing, name: 'Mapped',
    invite: 'halo-og://join/' + '7'.repeat(64),
  }, undefined, '::ffff:198.51.100.7');
  assert.equal(mappedBlocked.status, 429);
});

test('invites are deduplicated across retries and schemes, and foreign hosts get 409', async (t) => {
  const {request} = await setup(t);
  const first = await request('/v1/games', 'POST', listing, undefined, '192.0.2.10');
  assert.equal(first.status, 201);
  const firstLease = await first.json();
  // Same host re-registering the same invite (even with legacy scheme) replaces its row.
  const retry = await request('/v1/games', 'POST', {
    ...listing, name: 'Updated retry',
    invite: 'halo://join/' + 'a'.repeat(64),
  }, undefined, '192.0.2.10');
  assert.equal(retry.status, 201);
  const retryLease = await retry.json();
  assert.notEqual(retryLease.id, firstLease.id);
  const listed = await (await request('/v1/games?invite_scheme=halo-og')).json();
  assert.equal(listed.games.length, 1);
  assert.equal(listed.games[0].id, retryLease.id);
  assert.equal(listed.games[0].name, 'Updated retry');
  // A different host cannot register or hijack an active invite.
  const foreign = await request('/v1/games', 'POST', listing, undefined, '192.0.2.11');
  assert.equal(foreign.status, 409);
  assert.equal((await foreign.json()).error, 'duplicate_invite');
  // Deleting releases the invite cleanly.
  assert.equal((await request(`/v1/games/${retryLease.id}`, 'DELETE', undefined, retryLease.lease_token, '192.0.2.10')).status, 204);
  assert.equal((await request('/v1/games', 'POST', listing, undefined, '192.0.2.11')).status, 201);
});

test('GET sets short 2-3s edge cache headers and GET/PUT/DELETE enforce per-IP rate limits', async (t) => {
  const {request} = await setup(t, {inspectStorage: true});
  const created = await (await request('/v1/games', 'POST', listing, undefined, '192.0.2.20')).json();
  const getResp = await request('/v1/games?invite_scheme=halo-og', 'GET', undefined, undefined, '192.0.2.21');
  assert.equal(getResp.status, 200);
  assert.equal(getResp.headers.get('Cache-Control'), 'public, max-age=2, s-maxage=3');
  assert.equal(getResp.headers.get('CDN-Cache-Control'), 'public, max-age=3');
  // Exhaust GET rate limit (120/min) for 192.0.2.21; 121st gets 429, other IP still works.
  for (let i = 1; i < 120; i++) {
    assert.equal((await request('/v1/games', 'GET', undefined, undefined, '192.0.2.21')).status, 200);
  }
  const getLimited = await request('/v1/games', 'GET', undefined, undefined, '192.0.2.21');
  assert.equal(getLimited.status, 429);
  assert.equal(getLimited.headers.get('Retry-After'), '30');
  assert.equal(getLimited.headers.get('Cache-Control'), 'no-store');
  assert.equal((await request('/v1/games', 'GET', undefined, undefined, '192.0.2.22')).status, 200);
  // Exhaust PUT rate limit (60/min) for 192.0.2.20.
  for (let i = 0; i < 60; i++) {
    assert.equal((await request(`/v1/games/${created.id}`, 'PUT', listing, created.lease_token, '192.0.2.20')).status, 200);
  }
  const putLimited = await request(`/v1/games/${created.id}`, 'PUT', listing, created.lease_token, '192.0.2.20');
  assert.equal(putLimited.status, 429);
  assert.equal(putLimited.headers.get('Retry-After'), '30');
  // Exhaust DELETE rate limit (30/min) for 192.0.2.23 (even unauthorized probes are capped).
  for (let i = 0; i < 30; i++) {
    assert.equal((await request(`/v1/games/${created.id}`, 'DELETE', undefined, 'b'.repeat(64), '192.0.2.23')).status, 403);
  }
  const delLimited = await request(`/v1/games/${created.id}`, 'DELETE', undefined, 'b'.repeat(64), '192.0.2.23');
  assert.equal(delLimited.status, 429);
  assert.equal(delLimited.headers.get('Retry-After'), '30');
});
