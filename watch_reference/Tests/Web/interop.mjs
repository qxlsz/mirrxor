// Run from watch_reference with Node 22+ after installing webapp dependencies.
import assert from 'node:assert/strict'
import {spawn, execFileSync} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {once} from 'node:events'
import {mkdtempSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {createRequire} from 'node:module'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const root = pathToFileURL(resolve(process.argv[2] ?? '../webapp') + '/')
const {relay} = await import(new URL('server.mjs', root))
const {openReading} = await import(new URL('public/pair.js', root))
const WebSocket = createRequire(root)('ws')
const folder = mkdtempSync(resolve(tmpdir(), 'watch-web-'))
const binary = resolve(folder, 'test')

async function check(mode) {
  const server = relay({origin: '', production: false, sessionMs: mode === 'stop' ? 5000 : 1200})
  await once(server.listen(8080, '127.0.0.1'), 'listening')
  const origin = 'http://127.0.0.1:8080'
  const viewer = new WebSocket('ws://127.0.0.1:8080/relay', {origin})
  const frames = []
  viewer.on('message', data => frames.push(JSON.parse(data)))
  try {
    await once(viewer, 'open')
    viewer.send(JSON.stringify({type:'create'}))
    await once(viewer, 'message')
    const {token, expiresAt} = frames[0]
    const secret = randomBytes(32)
    const key = await crypto.subtle.importKey('raw', secret, 'AES-GCM', false, ['decrypt'])
    const phone = spawn(binary, [mode], {stdio:['pipe','ignore','inherit'], timeout:8000})
    const complete = Promise.all([once(viewer, 'close'), once(phone, 'exit')])
    phone.stdin.end(origin + '/pair#v=1&t=' + token + '&k=' + secret.toString('base64url') + '&e=' + expiresAt + '\n')
    const [[code], [exit]] = await complete
    assert.equal(exit, 0)
    // At expiry either the phone timer or the server timer can close first.
    if (mode === 'stop') assert.equal(code, 1000)
    else assert.ok(code === 1000 || code === 4001)
    assert.deepEqual(frames.map(f => f.type), ['waiting', 'connected', 'reading'])
    const message = frames[2]
    assert.equal(message.seq, 1)
    const reading = await openReading(key, token, message)
    assert.equal(reading.bpm, 72.5)
    assert.equal(reading.source, 'watch')
    await assert.rejects(openReading(key, token, {...message, seq:2}))
    console.log('Swift → relay → Web Crypto passed (' + mode + ')')
  } finally {
    viewer.terminate()
    server.close()
  }
}

try {
  execFileSync('swiftc', ['-DDEBUG', 'WebRelay.swift', 'WorkoutWire.swift', 'Tests/Web/Interop.swift', '-o', binary])
  await check('stop')
  await check('expiry')
} finally {
  rmSync(folder, {recursive:true, force:true})
}
