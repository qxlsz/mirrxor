// Run from watch_reference with Node 22+ (no npm install required).
// Uses an explicit webapp directory (argv[2]), ../webapp if present, or read-only
// git show from origin/qxlsz/web-vercel-relay (e5dbc02 / 1c08c74) into a cleaned temp dir.
import assert from 'node:assert/strict'
import {spawn, execFileSync} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {once} from 'node:events'
import {createServer, request as httpRequest} from 'node:http'
import {existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {arch, tmpdir} from 'node:os'
import {dirname, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const RELAY_COMMIT = process.env.WATCH_WEB_RELAY_COMMIT || 'e5dbc02'
const RELAY_COMMON_FILES = [
  'webapp/vercel.json',
  'webapp/lib/relay.mjs',
  'webapp/lib/store.mjs',
  'webapp/public/pair.js',
]

function gitFileExists(commit, rel) {
  try {
    execFileSync('git', ['cat-file', '-e', `${commit}:${rel}`], {stdio: 'pipe'})
    return true
  } catch {
    return false
  }
}

function materializeWebapp(folder) {
  const explicit = process.argv[2] ? resolve(process.argv[2]) : null
  if (explicit && existsSync(resolve(explicit, 'lib/relay.mjs'))) {
    return explicit
  }
  const sibling = resolve('../webapp')
  if (!explicit && existsSync(resolve(sibling, 'lib/relay.mjs'))) {
    return sibling
  }
  const extracted = resolve(folder, 'webapp')
  const serverFile = gitFileExists(RELAY_COMMIT, 'webapp/loopback.mjs')
    ? 'webapp/loopback.mjs'
    : 'webapp/server.mjs'
  for (const rel of [serverFile, ...RELAY_COMMON_FILES]) {
    const content = execFileSync('git', ['show', `${RELAY_COMMIT}:${rel}`], {encoding: 'utf8'})
    const target = resolve(folder, rel)
    mkdirSync(dirname(target), {recursive: true})
    writeFileSync(target, content)
  }
  return extracted
}

function catalystFlags() {
  const sdk = execFileSync('xcrun', ['--show-sdk-path'], {encoding: 'utf8'}).trim()
  const support = `${sdk}/System/iOSSupport`
  const machine = arch() === 'arm64' ? 'arm64' : 'x86_64'
  return [
    '-target', `${machine}-apple-ios17.0-macabi`,
    '-sdk', sdk,
    '-Fsystem', `${support}/System/Library/Frameworks`,
    '-I', `${support}/usr/lib/swift`,
    '-L', `${support}/usr/lib/swift`,
  ]
}

function compileSourceParitySwift(workDir) {
  const hkDir = resolve(workDir, 'hkmod')
  mkdirSync(hkDir, {recursive: true})
  const flags = catalystFlags()
  execFileSync(
    'swiftc',
    [
      '-swift-version', '5', '-suppress-warnings',
      '-module-name', 'HealthKit', '-emit-module', '-emit-library',
      '-parse-as-library', 'Tests/Source/HealthKit.swift',
      '-o', resolve(hkDir, 'libHealthKit.dylib'),
      '-emit-module-path', resolve(hkDir, 'HealthKit.swiftmodule'),
      ...flags,
    ],
    {stdio: 'pipe'},
  )
  const binary = resolve(workDir, 'relay_source_interop')
  execFileSync(
    'swiftc',
    [
      '-DDEBUG', '-swift-version', '5', '-suppress-warnings',
      'Reference.swift', 'HealthReader.swift', 'Relay.swift',
      'Pairing.swift', 'WorkoutWire.swift', 'PhoneBridge.swift', 'WebRelay.swift',
      'Tests/Web/RelaySourceInterop.swift',
      '-I', hkDir, '-L', hkDir, '-lHealthKit',
      '-Xlinker', '-rpath', '-Xlinker', hkDir,
      ...flags,
      '-o', binary,
    ],
    {stdio: 'pipe'},
  )
  return binary
}

function compileSwift(workDir, webRelaySourcePath, outName = 'test') {
  const binary = resolve(workDir, outName)
  execFileSync(
    'swiftc',
    ['-DDEBUG', webRelaySourcePath, 'WorkoutWire.swift', 'Tests/Web/Interop.swift', '-o', binary],
    {stdio: 'pipe'},
  )
  return binary
}

async function startHarness({
  clock = () => Date.now(),
  inviteMs = 120000,
  sessionMs = 5000,
  delaySendMs = 0,
  tamperSendReply = null,
  redirectJoin = false,
  origin = null,
} = {}, modules) {
  const db = modules.memory(clock)
  const upstashCommands = []
  const requests = []
  let mockUpstash = null
  let server = null

  mockUpstash = createServer(async (req, res) => {
    assert.equal(req.url, '/')
    assert.equal(req.method, 'POST')
    assert.equal(req.headers.authorization, 'Bearer mock-upstash-token')
    let raw = ''
    for await (const c of req) raw += c
    const cmd = JSON.parse(raw)
    upstashCommands.push(cmd)
    const result = db(cmd)
    res.writeHead(200, {'Content-Type': 'application/json'})
    res.end(JSON.stringify({result}))
  })
  await once(mockUpstash.listen(0, '127.0.0.1'), 'listening')
  const upstashUrl = `http://127.0.0.1:${mockUpstash.address().port}`

  const store = modules.redis(
    {
      UPSTASH_REDIS_REST_URL: 'https://mock.upstash.invalid',
      UPSTASH_REDIS_REST_TOKEN: 'mock-upstash-token',
    },
    (url, init) => {
      assert.equal(url.origin, 'https://mock.upstash.invalid')
      assert.equal(init.redirect, 'error')
      return new Promise((resolvePromise, rejectPromise) => {
        const req = httpRequest(upstashUrl, {
          method: init.method,
          headers: init.headers,
          agent: false,
        }, (res) => {
          let raw = ''
          res.on('data', (c) => { raw += c })
          res.on('end', () => resolvePromise({
            ok: res.statusCode >= 200 && res.statusCode < 300,
            status: res.statusCode,
            json: async () => JSON.parse(raw),
          }))
        })
        req.on('error', rejectPromise)
        req.end(init.body)
      })
    },
  )

  const inner = modules.relay({origin, store, inviteMs, sessionMs})
  const innerHandler = inner.listeners('request')[0]

  server = createServer(async (req, res) => {
    const rec = {
      method: req.method,
      url: req.url,
      headers: {...req.headers},
    }
    requests.push(rec)

    if (redirectJoin && req.url === '/api/join') {
      res.writeHead(302, {Location: 'http://127.0.0.1:8080/evil'})
      res.end()
      return
    }
    if (req.url === '/evil') {
      res.writeHead(200, {'Content-Type': 'application/json'})
      res.end(JSON.stringify({error: 'should_not_follow_redirect'}))
      return
    }
    if (delaySendMs > 0 && req.url === '/api/send') {
      await new Promise((r) => setTimeout(r, delaySendMs))
    }
    if (tamperSendReply && req.url === '/api/send') {
      // Drain body then return tampered ack or status
      for await (const _ of req) {}
      res.writeHead(tamperSendReply.status, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'})
      res.end(JSON.stringify(tamperSendReply.body))
      return
    }
    innerHandler(req, res)
  })
  await once(server.listen(8080, '127.0.0.1'), 'listening')
  const baseOrigin = 'http://127.0.0.1:8080'

  function sendHttp(urlStr, {method = 'POST', headers = {}, body} = {}) {
    return new Promise((resolvePromise, rejectPromise) => {
      const req = httpRequest(urlStr, {method, headers, agent: false}, (res) => {
        let raw = ''
        res.on('data', (c) => { raw += c })
        res.on('end', () => {
          resolvePromise({status: res.statusCode, body: raw ? JSON.parse(raw) : null})
        })
      })
      req.on('error', rejectPromise)
      req.end(body)
    })
  }

  async function api(op, data, auth = {}, cursor = 0) {
    const get = op === 'poll' || op === 'healthz'
    const headers = {Origin: baseOrigin}
    if (auth.token) {
      headers.Authorization = 'Bearer ' + auth.token
      headers['X-Session-Id'] = auth.sessionId
    }
    if (op === 'poll') headers['X-Cursor'] = String(cursor)
    else if (!get) headers['Content-Type'] = 'application/json'
    return sendHttp(baseOrigin + '/api/' + op, {
      method: get ? 'GET' : 'POST',
      headers,
      body: get ? undefined : JSON.stringify(data),
    })
  }

  async function createSession() {
    const res = await api('session', {})
    assert.equal(res.status, 200)
    const secret = randomBytes(32)
    const key = await crypto.subtle.importKey('raw', secret, 'AES-GCM', false, ['decrypt'])
    const {invite, sessionId, viewerToken, expiresAt, now} = res.body
    const link = `${baseOrigin}/pair#v=1&t=${invite}&k=${secret.toString('base64url')}&e=${expiresAt}`
    return {
      invite,
      secretB64: secret.toString('base64url'),
      key,
      viewerAuth: {sessionId, token: viewerToken},
      expiresAt,
      now,
      link,
    }
  }

  async function close() {
    const p1 = once(server, 'close')
    const p2 = once(mockUpstash, 'close')
    server.closeAllConnections()
    server.close()
    mockUpstash.closeAllConnections()
    mockUpstash.close()
    await Promise.all([p1, p2])
  }

  return {api, createSession, requests, upstashCommands, db, baseOrigin, close}
}

function runSwift(binary, args, stdinLine, timeoutMs = 8000) {
  return new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(binary, args, {stdio: ['pipe', 'pipe', 'pipe']})
    let stdout = ''
    let stderr = ''
    const timer = setTimeout(() => {
      child.kill('SIGKILL')
      rejectPromise(new Error(`Swift process timed out (${args.join(' ')})`))
    }, timeoutMs)
    child.stdout.on('data', (d) => { stdout += d.toString('utf8') })
    child.stderr.on('data', (d) => { stderr += d.toString('utf8') })
    child.on('error', (err) => { clearTimeout(timer); rejectPromise(err) })
    child.on('exit', (code, signal) => {
      clearTimeout(timer)
      resolvePromise({code, signal, stdout, stderr})
    })
    child.stdin.end(stdinLine + '\n')
  })
}

function assertZeroPlaintextLogs(output, forbidden) {
  for (const needle of forbidden) {
    assert.ok(!output.includes(needle), `Secret/plaintext leaked in Swift output`)
  }
}

async function runCoreSuite(binary, modules) {
  const results = {}

  // 1. Happy path: multi-frame E2EE, AAD & tamper rejection, replay 409, phone stop/teardown, zero-plaintext logs
  {
    const h = await startHarness({sessionMs: 5000}, modules)
    try {
      const s = await h.createSession()
      const swiftPromise = runSwift(binary, ['stop'], s.link)

      // Poll until both frames arrive before Swift calls stop()
      const collected = []
      let cursor = 0
      for (let i = 0; i < 40 && collected.length < 2; i++) {
        await new Promise((r) => setTimeout(r, 30))
        const poll = await h.api('poll', undefined, s.viewerAuth, cursor)
        assert.equal(poll.status, 200)
        if (poll.body.status === 'connected') {
          for (const f of poll.body.frames) {
            assert.ok(f.seq > cursor)
            cursor = f.seq
            collected.push(f)
          }
        }
      }
      assert.equal(collected.length, 2, 'Expected 2 encrypted frames before stop')
      assert.deepEqual(collected.map((f) => f.seq), [1, 2])

      // Verify Web Crypto AES-256-GCM decryption via unmodified 1c08c74 openReading
      const r1 = await modules.openReading(s.key, s.invite, collected[0])
      const r2 = await modules.openReading(s.key, s.invite, collected[1])
      assert.equal(r1.bpm, 72.5)
      assert.equal(r1.source, 'watch')
      assert.equal(r2.bpm, 74)
      assert.equal(r2.source, 'watch')

      // Verify AAD integrity (wrong seq, wrong invite) and ciphertext/IV/tag tamper rejection
      await assert.rejects(modules.openReading(s.key, s.invite, {...collected[0], seq: 2}))
      await assert.rejects(modules.openReading(s.key, randomBytes(32).toString('base64url'), collected[0]))
      for (const idx of [0, 12, -1]) {
        const bytes = Buffer.from(collected[0].box, 'base64')
        bytes[idx < 0 ? bytes.length - 1 : idx] ^= 1
        await assert.rejects(modules.openReading(s.key, s.invite, {seq: 1, box: bytes.toString('base64')}))
      }

      // Replay & sequence skip rejection (409) using sender's captured bearer token
      const sendReq = h.requests.find((r) => r.url === '/api/send')
      assert.ok(sendReq, 'Expected POST /api/send request')
      const senderAuth = {
        sessionId: sendReq.headers['x-session-id'],
        token: sendReq.headers.authorization.slice('Bearer '.length),
      }
      const replay1 = await h.api('send', {seq: 1, box: collected[0].box}, senderAuth)
      assert.equal(replay1.status, 409, 'Replay seq 1 must return 409')
      const skip4 = await h.api('send', {seq: 4, box: collected[0].box}, senderAuth)
      assert.equal(skip4.status, 409, 'Skipped seq 4 must return 409')

      // Wait for Swift stop() + POST /api/stop teardown
      const proc = await swiftPromise
      assert.equal(proc.code, 0, `stop scenario failed: ${proc.stderr}`)
      assertZeroPlaintextLogs(proc.stdout + proc.stderr, [
        s.invite, s.secretB64, senderAuth.sessionId, senderAuth.token, '72.5', '74', collected[0].box, 'Bearer',
      ])

      // Verify viewer observes room deletion on next poll
      const afterStop = await h.api('poll', undefined, s.viewerAuth, cursor)
      assert.equal(afterStop.status, 200)
      assert.deepEqual(afterStop.body, {status: 'stopped', frames: []})

      // Verify exact HTTP contract on all Swift requests
      const swiftReqs = h.requests.filter((r) => r.url === '/api/join' || r.url === '/api/stop' || (r.url === '/api/send' && r === sendReq))
      for (const r of swiftReqs) {
        assert.equal(r.headers.origin, h.baseOrigin)
        assert.equal(r.headers['content-encoding'], undefined)
        assert.ok(!r.url.includes('?'))
      }
      assert.ok(h.requests.some((r) => r.method === 'POST' && r.url === '/api/stop'), 'Phone must POST /api/stop')
      assert.ok(h.upstashCommands.length >= 5, 'Expected mock Upstash REST EVAL calls')
      results.stop_e2ee_replay_teardown = true
    } finally {
      await h.close()
    }
  }

  // 2. Single-use atomic join: second joiner rejected with 410, never retries
  {
    const h = await startHarness({sessionMs: 5000}, modules)
    try {
      const s = await h.createSession()
      // Claim invite via first Swift client
      const first = runSwift(binary, ['stop'], s.link)
      for (let i = 0; i < 40; i++) {
        if (h.requests.some((r) => r.url === '/api/join')) break
        await new Promise((r) => setTimeout(r, 20))
      }
      // Give first join a moment to complete atomically
      await new Promise((r) => setTimeout(r, 60))
      const second = await runSwift(binary, ['join_fail'], s.link)
      assert.equal(second.code, 0, `single-use second join failed: ${second.stderr}`)
      assertZeroPlaintextLogs(second.stdout + second.stderr, [s.invite, s.secretB64])
      const joinCount = h.requests.filter((r) => r.url === '/api/join').length
      assert.equal(joinCount, 2, 'Second join must not retry after 410')
      const firstProc = await first
      assert.equal(firstProc.code, 0)
      results.single_use_join = true
    } finally {
      await h.close()
    }
  }

  // 3. Expired invite rejected atomically by server (410), no retry
  {
    let fakeNow = Date.now()
    const h = await startHarness({clock: () => fakeNow, inviteMs: 120000, sessionMs: 5000}, modules)
    try {
      const s = await h.createSession()
      fakeNow += 121000 // Advance Redis past invite TTL
      const proc = await runSwift(binary, ['join_fail'], s.link)
      assert.equal(proc.code, 0, `expired invite failed: ${proc.stderr}`)
      assert.equal(h.requests.filter((r) => r.url === '/api/join').length, 1)
      results.expired_invite = true
    } finally {
      await h.close()
    }
  }

  // 4. D5 Clock skew: -6 s / -30 s negative phone skew & +5 s positive phone skew
  for (const [label, serverShiftMs, phoneSampleShiftMs] of [
    ['clock_skew_neg5s', 6000, -5000],
    ['clock_skew_neg30s', 30000, -5000],
    ['clock_skew_pos5s', -118000, 4800],
  ]) {
    let offset = serverShiftMs
    const h = await startHarness({clock: () => Date.now() + offset, inviteMs: 120000, sessionMs: 5000}, modules)
    try {
      // For pos5s: invite expires in 2 s on server, while phone clock is ahead so e < phone Date()
      const s = await h.createSession()
      const procPromise = runSwift(binary, ['clock_skew', '8000', String(phoneSampleShiftMs)], s.link)
      let frame = null
      for (let i = 0; i < 40 && !frame; i++) {
        await new Promise((r) => setTimeout(r, 25))
        const poll = await h.api('poll', undefined, s.viewerAuth, 0)
        if (poll.body?.frames?.length) frame = poll.body.frames[0]
      }
      assert.ok(frame, `Expected frame under ${label}`)
      const reading = await modules.openReading(s.key, s.invite, frame)
      assert.ok(reading, `openReading must accept skewed sample (${label})`)
      assert.equal(reading.bpm, 76.25)
      assert.equal(reading.source, 'watch')
      // Verify 1c08c74 app.js one-time freshness rule: sampleAge = Date.now() - timestampMs in [-5000, 10000]
      const sampleAge = Date.now() - reading.timestampMs
      assert.ok(sampleAge >= -5000 && sampleAge <= 10000, `app.js freshness out of range for ${label}: ${sampleAge}ms`)
      const proc = await procPromise
      assert.equal(proc.code, 0, `${label} failed: ${proc.stderr}`)
      results[label] = true
    } finally {
      await h.close()
    }
  }

  // 5. Sender GET /api/poll keepalive + viewer-initiated POST /api/stop detection
  {
    const h = await startHarness({sessionMs: 10000}, modules)
    try {
      const s = await h.createSession()
      const procPromise = runSwift(binary, ['viewer_stop', '120'], s.link)
      // Wait for at least 2 sender GET /api/poll calls while idle
      for (let i = 0; i < 60; i++) {
        const senderPolls = h.requests.filter((r) => r.method === 'GET' && r.url === '/api/poll')
        if (senderPolls.length >= 2) break
        await new Promise((r) => setTimeout(r, 30))
      }
      const senderPolls = h.requests.filter((r) => r.method === 'GET' && r.url === '/api/poll')
      assert.ok(senderPolls.length >= 2, 'Expected idle sender GET /api/poll keepalives')
      for (const p of senderPolls) {
        assert.equal(p.headers.origin, h.baseOrigin)
        assert.equal(p.headers['x-cursor'], '0')
        assert.ok(p.headers['x-session-id'])
        assert.ok(p.headers.authorization?.startsWith('Bearer '))
      }
      // Viewer stops the room
      const stopRes = await h.api('stop', {}, s.viewerAuth)
      assert.equal(stopRes.status, 204)
      const proc = await procPromise
      assert.equal(proc.code, 0, `viewer_stop failed: ${proc.stderr}`)
      results.poll_keepalive_and_viewer_stop = true
    } finally {
      await h.close()
    }
  }

  // 6. Monotonic session expiry
  {
    const h = await startHarness({sessionMs: 900}, modules)
    try {
      const s = await h.createSession()
      const procPromise = runSwift(binary, ['expiry'], s.link)
      let frame = null
      for (let i = 0; i < 30 && !frame; i++) {
        await new Promise((r) => setTimeout(r, 25))
        const poll = await h.api('poll', undefined, s.viewerAuth, 0)
        if (poll.body?.frames?.length) frame = poll.body.frames[0]
      }
      assert.ok(frame, 'Expected reading before session expiry')
      const reading = await modules.openReading(s.key, s.invite, frame)
      assert.equal(reading.bpm, 72.5)
      const proc = await procPromise
      assert.equal(proc.code, 0, `expiry failed: ${proc.stderr}`)
      const after = await h.api('poll', undefined, s.viewerAuth, 1)
      assert.deepEqual(after.body, {status: 'stopped', frames: []})
      results.monotonic_expiry = true
    } finally {
      await h.close()
    }
  }

  // 7. In-flight send serialization & ambiguous/409 send failure teardown
  {
    const h = await startHarness({sessionMs: 5000, delaySendMs: 360}, modules)
    try {
      const s = await h.createSession()
      const proc = await runSwift(binary, ['in_flight'], s.link)
      assert.equal(proc.code, 0, `in_flight failed: ${proc.stderr}`)
      const sends = h.requests.filter((r) => r.url === '/api/send')
      assert.equal(sends.length, 2, 'Overlapping send while in-flight must be dropped locally')
      results.serialized_sends = true
    } finally {
      await h.close()
    }
  }
  for (const [label, tamper] of [
    ['send_409_teardown', {status: 409, body: {error: 'unavailable'}}],
    ['send_bad_ack_teardown', {status: 200, body: {status: 'connected', seq: 99, now: Date.now(), expiresAt: Date.now() + 5000}}],
  ]) {
    const h = await startHarness({sessionMs: 5000, tamperSendReply: tamper}, modules)
    try {
      const s = await h.createSession()
      const proc = await runSwift(binary, ['send_conflict'], s.link)
      assert.equal(proc.code, 0, `${label} failed: ${proc.stderr}`)
      assert.equal(h.requests.filter((r) => r.url === '/api/send').length, 1, 'Must never retry failed/ambiguous send')
      results[label] = true
    } finally {
      await h.close()
    }
  }

  // 8. Redirect refusal (NoRedirect)
  {
    const h = await startHarness({redirectJoin: true}, modules)
    try {
      const s = await h.createSession()
      const proc = await runSwift(binary, ['join_fail'], s.link)
      assert.equal(proc.code, 0, `redirect refusal failed: ${proc.stderr}`)
      assert.ok(!h.requests.some((r) => r.url === '/evil'), 'Must never follow HTTP redirect')
      results.redirect_refused = true
    } finally {
      await h.close()
    }
  }

  // 9. PUBLIC_ORIGIN = https://mirrxor.com production endpoint alignment check
  {
    const db = modules.memory(() => Date.now())
    const prodEndpoint = (op) => modules.endpoint(op, {origin: 'https://mirrxor.com', store: db})
    const prodServer = createServer((req, res) => {
      const op = req.url.slice('/api/'.length)
      prodEndpoint(op)(req, res)
    })
    await once(prodServer.listen(0, '127.0.0.1'), 'listening')
    const prodBase = `http://127.0.0.1:${prodServer.address().port}`
    const callProd = (path, method, headers, body) => new Promise((resP, rejP) => {
      const req = httpRequest(prodBase + path, {method, headers, agent: false}, (res) => {
        let raw = ''
        res.on('data', (c) => { raw += c })
        res.on('end', () => resP({status: res.statusCode, body: raw ? JSON.parse(raw) : null}))
      })
      req.on('error', rejP)
      req.end(body)
    })
    try {
      // Simulate Vercel edge headers for https://mirrxor.com
      const edgeHeaders = {
        Host: 'mirrxor.com',
        Origin: 'https://mirrxor.com',
        'X-Forwarded-Proto': 'https',
        'X-Vercel-Forwarded-For': '192.0.2.10',
        'Content-Type': 'application/json',
      }
      const sessRes = await callProd('/api/session', 'POST', edgeHeaders, '{}')
      assert.equal(sessRes.status, 200)
      const sess = sessRes.body
      const joinRes = await callProd('/api/join', 'POST', edgeHeaders, JSON.stringify({invite: sess.invite}))
      assert.equal(joinRes.status, 200)
      const joined = joinRes.body
      // Wrong origin rejected with 403
      const badOriginRes = await callProd('/api/poll', 'GET', {
        Host: 'mirrxor.com',
        Origin: 'https://evil.example',
        'X-Forwarded-Proto': 'https',
        'X-Vercel-Forwarded-For': '192.0.2.10',
        'X-Session-Id': joined.sessionId,
        Authorization: 'Bearer ' + joined.senderToken,
      })
      assert.equal(badOriginRes.status, 403)
      // Healthz contract (safe preconfiguration report in e5dbc02, ok:true in 1c08c74)
      const healthRes = await callProd('/api/healthz', 'GET', {
        Host: 'mirrxor.com',
        'X-Forwarded-Proto': 'https',
      })
      assert.equal(healthRes.status, 200)
      assert.equal(healthRes.body?.ok, true)
      results.public_origin_mirrxor_alignment = true
    } finally {
      const p = once(prodServer, 'close')
      prodServer.closeAllConnections()
      prodServer.close()
      await p
    }
  }

  // 14. Three-way source attribution parity across CSV, Mac Desk, and HTTPS WebRelay +
  //     CSV cancellation/revocation on WebRelay start + stop teardown + zero plaintext logging.
  if (modules.sourceParityBinary) {
    const h = await startHarness({sessionMs: 15000}, modules)
    const auditTmp = mkdtempSync(resolve(tmpdir(), 'watch-web-csv-audit-'))
    try {
      const s = await h.createSession()
      const procPromise = new Promise((resolvePromise) => {
        const child = spawn(modules.sourceParityBinary, [s.link, auditTmp], {
          env: {...process.env, TMPDIR: auditTmp},
          stdio: ['ignore', 'pipe', 'pipe'],
        })
        let stdout = ''
        let stderr = ''
        child.stdout.on('data', (c) => { stdout += c })
        child.stderr.on('data', (c) => { stderr += c })
        child.on('close', (code) => resolvePromise({code, stdout, stderr}))
      })

      // Poll as browser viewer to collect every encrypted frame before phone tears down
      const viewerFrames = []
      let cursor = 0
      let sawStopped = false
      for (let i = 0; i < 120; i++) {
        const poll = await h.api('poll', undefined, s.viewerAuth, cursor)
        if (poll.body?.frames?.length) {
          for (const f of poll.body.frames) {
            viewerFrames.push(f)
            cursor = Math.max(cursor, f.seq)
          }
        }
        if (poll.body?.status === 'stopped') {
          sawStopped = true
          break
        }
        await new Promise((r) => setTimeout(r, 25))
      }

      const proc = await procPromise
      assert.equal(proc.code, 0, `three-way source parity failed: ${proc.stderr || proc.stdout}`)
      assertZeroPlaintextLogs(proc.stdout + proc.stderr, [
        s.invite, s.secretB64, '72.5', '78.0', '99.0', '131.0', 'Polar H10', '张伟', '迈金',
      ])
      const report = JSON.parse(proc.stdout.trim())
      assert.equal(report.parity_csv_mac_web_exclusions, true)
      assert.equal(report.mac_and_csv_bpms_match, true)
      assert.equal(report.csv_row_count, 2)
      assert.equal(report.mac_sent, 2)
      assert.equal(report.web_sent, 2)
      assert.equal(report.web_sent_after_stop, 2)
      assert.equal(report.web_active_after_stop, false)
      assert.equal(report.csv_excluded, 9)
      assert.equal(report.mac_excluded, 9)
      assert.equal(report.web_excluded, 9)
      assert.equal(report.csv_unknown, 4)
      assert.equal(report.mac_unknown, 4)
      assert.equal(report.web_unknown, 4)
      assert.deepEqual(report.csv_reasons, report.mac_reasons)
      assert.deepEqual(report.mac_reasons, report.web_reasons)
      assert.equal(report.csv_cleared_on_web_relay_start, true)
      assert.equal(report.csv_handle_revoked_on_web_relay_start, true)
      assert.equal(report.csv_temp_files, 0)

      // Viewer must see room stopped after phone POST /api/stop
      if (!sawStopped) {
        const stopPoll = await h.api('poll', undefined, s.viewerAuth, cursor)
        sawStopped = stopPoll.body?.status === 'stopped'
      }
      assert.equal(sawStopped, true, 'Viewer must observe status == stopped after phone teardown')
      assert.ok(h.requests.some((r) => r.method === 'POST' && r.url === '/api/stop'))

      // Verify exact 2 encrypted /api/send calls and browser Web Crypto decryption -> [72.5, 78.0] only
      const sendReqs = h.requests.filter((r) => r.method === 'POST' && r.url === '/api/send')
      assert.equal(sendReqs.length, 2, `Expected exactly 2 encrypted sends, got ${sendReqs.length}`)
      assert.equal(viewerFrames.length, 2, `Expected 2 decrypted viewer frames, got ${viewerFrames.length}`)
      const decryptedBpms = []
      for (const frame of viewerFrames) {
        const reading = await modules.openReading(s.key, s.invite, frame)
        assert.ok(reading, `openReading failed for seq ${frame.seq}`)
        assert.equal(reading.source, 'watch')
        decryptedBpms.push(reading.bpm)
      }
      assert.deepEqual(decryptedBpms, [72.5, 78.0])

      // Verify zero plaintext biometrics or device names ever reached mock Upstash Redis
      const upstashWire = JSON.stringify(h.upstashCommands)
      assertZeroPlaintextLogs(upstashWire, [
        '72.5', '78.0', '99.0', '131.0', 'Polar', '张伟', '迈金', s.secretB64,
      ])
      results.three_way_source_parity_csv_cancel_and_web_teardown = true
    } finally {
      rmSync(auditTmp, {recursive: true, force: true})
      await h.close()
    }
  }

  return results
}

async function runSeededMutations(folder, modules) {
  const original = readFileSync('WebRelay.swift', 'utf8')
  const mutations = [
    {
      name: 'reintroduce D5 <= 125 clock-skew cliff',
      find: 'self.expires = Date(timeIntervalSince1970: Double(ms) / 1000)',
      replace: 'let exp = Date(timeIntervalSince1970: Double(ms) / 1000); guard exp > Date(), exp.timeIntervalSince(Date()) <= 125 else { return nil }; self.expires = exp',
      check: async (bin) => {
        const h = await startHarness({clock: () => Date.now() + 30000}, modules)
        try {
          const s = await h.createSession()
          const proc = await runSwift(bin, ['clock_skew', '8000', '-5000'], s.link)
          return proc.code !== 0
        } finally { await h.close() }
      },
    },
    {
      name: 'drop Origin header on requests',
      find: 'req.setValue(origin, forHTTPHeaderField: "Origin")',
      replace: '// Origin dropped',
      check: async (bin) => {
        const h = await startHarness({sessionMs: 5000}, modules)
        try {
          const s = await h.createSession()
          const proc = await runSwift(bin, ['stop'], s.link)
          return proc.code !== 0
        } finally { await h.close() }
      },
    },
    {
      name: 'drop Authorization Bearer header',
      find: 'req.setValue("Bearer " + credentials.token, forHTTPHeaderField: "Authorization")',
      replace: '// Auth dropped',
      check: async (bin) => {
        const h = await startHarness({sessionMs: 5000}, modules)
        try {
          const s = await h.createSession()
          const proc = await runSwift(bin, ['stop'], s.link)
          return proc.code !== 0
        } finally { await h.close() }
      },
    },
    {
      name: 'corrupt AES-GCM AAD format',
      find: 'let aad = Data("v1:\\(invite):\\(seq)".utf8)',
      replace: 'let aad = Data("v2:\\(invite):\\(seq)".utf8)',
      check: async (bin) => {
        const h = await startHarness({sessionMs: 5000}, modules)
        try {
          const s = await h.createSession()
          const p = runSwift(bin, ['stop'], s.link)
          let frame = null
          for (let i = 0; i < 40 && !frame; i++) {
            await new Promise((r) => setTimeout(r, 25))
            const poll = await h.api('poll', undefined, s.viewerAuth, 0)
            if (poll.body?.frames?.length) frame = poll.body.frames[0]
          }
          await p
          if (!frame) return true
          try {
            await modules.openReading(s.key, s.invite, frame)
            return false
          } catch {
            return true
          }
        } finally { await h.close() }
      },
    },
    {
      name: 'skip POST /api/stop on teardown',
      find: 'guard notifyServer, let activeCreds,',
      replace: 'guard false, notifyServer, let activeCreds,',
      check: async (bin) => {
        const h = await startHarness({sessionMs: 5000}, modules)
        try {
          const s = await h.createSession()
          await runSwift(bin, ['stop'], s.link)
          const poll = await h.api('poll', undefined, s.viewerAuth, 0)
          return poll.body?.status !== 'stopped'
        } finally { await h.close() }
      },
    },
    {
      name: 'skip reply.seq == nextSeq acknowledgement check',
      find: 'reply.seq == nextSeq,',
      replace: 'reply.seq >= 0,',
      check: async (bin) => {
        const h = await startHarness(
          {sessionMs: 5000, tamperSendReply: {status: 200, body: {status: 'connected', seq: 99, now: Date.now(), expiresAt: Date.now() + 5000}}},
          modules,
        )
        try {
          const s = await h.createSession()
          const proc = await runSwift(bin, ['send_conflict'], s.link)
          return proc.code !== 0
        } finally { await h.close() }
      },
    },
  ]

  const outcomes = {}
  for (let i = 0; i < mutations.length; i++) {
    const m = mutations[i]
    assert.ok(original.includes(m.find), `Mutation target missing: ${m.name}`)
    const mutPath = resolve(folder, `WebRelay_mut_${i}.swift`)
    writeFileSync(mutPath, original.replace(m.find, m.replace))
    const bin = compileSwift(folder, mutPath, `mut_${i}`)
    const caught = await m.check(bin)
    assert.equal(caught, true, `Seeded mutation was NOT caught: ${m.name}`)
    outcomes[m.name] = {caught: true}
  }
  return outcomes
}

const folder = mkdtempSync(resolve(tmpdir(), 'watch-web-https-'))
try {
  const webappDir = materializeWebapp(folder)
  const root = pathToFileURL(webappDir + '/')
  const serverEntry = existsSync(resolve(webappDir, 'loopback.mjs')) ? 'loopback.mjs' : 'server.mjs'
  const {relay} = await import(new URL(serverEntry, root))
  const {endpoint} = await import(new URL('lib/relay.mjs', root))
  const {memory, redis} = await import(new URL('lib/store.mjs', root))
  const {openReading} = await import(new URL('public/pair.js', root))
  const sourceParityBinary = compileSourceParitySwift(folder)
  const modules = {relay, endpoint, memory, redis, openReading, sourceParityBinary}

  const binary = compileSwift(folder, 'WebRelay.swift', 'interop')
  const scenarios = await runCoreSuite(binary, modules)
  const seeded_mutations = await runSeededMutations(folder, modules)
  console.log(JSON.stringify({
    relay_source: webappDir.startsWith(folder) ? `git:${RELAY_COMMIT}` : webappDir,
    scenarios_passed: Object.keys(scenarios).length,
    scenarios,
    seeded_mutations_caught: Object.keys(seeded_mutations).length,
    seeded_mutations,
  }, null, 2))
} finally {
  rmSync(folder, {recursive: true, force: true})
}
