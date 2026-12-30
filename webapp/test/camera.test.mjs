import test from 'node:test'
import assert from 'node:assert/strict'
import {startCamera} from '../public/camera.js'

// Synthetic RGBA frames only. Blue pixel pair acts as deterministic sensor
// variation; its sum stays constant. No browser, hardware or network needed.
function fixture(t) {
  let callback, stops=0, tick, now=0
  const readings=[], states=[]
  const track = Object.assign(new EventTarget(),{stop(){stops++}})
  const stream = {getTracks:()=>[track],getVideoTracks:()=>[track]}
  const video = {
    readyState:4,
    play:async()=>{}, pause(){},
    requestVideoFrameCallback(fn){callback=fn; return 1},
    cancelVideoFrameCallback(){callback=null}
  }
  const pixels = new Uint32Array(160*160)
  const ctx = {drawImage(){},getImageData:()=>({data:new Uint8Array(pixels.buffer)})}
  const mediaDevices = {async getUserMedia(constraints){
    assert.equal(constraints.audio,false)
    return stream
  }}
  const globals = {
    navigator:{mediaDevices},window:new EventTarget(),
    document:Object.assign(new EventTarget(),{createElement:()=>({getContext:()=>ctx})}),
    setInterval(fn){tick=fn; return 1}, clearInterval(){tick=null},
    performance:{now:()=>now}
  }
  for (const [key,value] of Object.entries(globals)) {
    const old=Object.getOwnPropertyDescriptor(globalThis,key)
    Object.defineProperty(globalThis,key,{configurable:true,value})
    t.after(()=>{
      if (old) Object.defineProperty(globalThis,key,old)
      else delete globalThis[key]
    })
  }
  function frame(i, bpm=90, id=i, globalLight=false, interval=40) {
    now=i*interval
    const g = Math.round(120+(typeof bpm==='function' ? bpm(i) : 3*Math.sin(2*Math.PI*bpm*id/1500)))
    pixels.fill((255<<24)|(90<<16)|(g<<8)|160)
    if (!globalLight) {
      for(let y=0;y<160;y++) {
        for(const x of [8,16,143,151]) pixels[160*y+x]=0
      }
    }
    const p = 43*160+74
    for (const [k,v] of [id%32,Math.floor(id/32)%32].entries()) {
      pixels[p+2*k]+=v<<16
      pixels[p+2*k+1]-=v<<16
    }
    callback(now,{mediaTime:i/25})
  }
  return {
    start:signal=>startCamera(video,{signal,onState:s=>states.push(s),onReading:r=>readings.push(r)}),
    frame,video,track,stream,mediaDevices,readings,states,
    stall(){now+=600; tick()},
    stopped(){
      assert.equal(stops,1)
      assert.ok(!callback && !tick && !video.srcObject)
    }
  }
}

for (const rate of [60,90,120]) {
  test('POS recovers '+rate+' BPM then clears on capture loss',async t=>{
    const f=fixture(t)
    const camera=await f.start()
    for(let i=0;i<500;i++) f.frame(i,rate)
    assert.ok(f.readings.every(r=>r.bpm===null))
    f.frame(500,rate)
    const result=f.readings.at(-1)
    assert.equal(result.bpm,rate)
    assert.equal(result.trace.length,600)
    assert.equal(result.rois.length,3)
    assert.ok(result.trace.every(v=>Math.abs(v)<=1))
    for(let i=501;i<=525;i++) f.frame(i,rate)
    assert.equal(f.readings.filter(r=>r.bpm).length,2)
    f.stall()
    assert.equal(f.readings.at(-1).status,'stale')
    assert.equal(f.readings.at(-1).bpm,null)
    camera.stop()
    camera.stop()
    f.stopped()
    assert.deepEqual(f.states,['starting','running','stopped'])
  })
}

let seed=123
function noise() {
  seed=(Math.imul(seed,1664525)+1013904223)>>>0
  return 8*(seed/2**32-.5)
}
for (const [name,input] of Object.entries({
  flat:0, low:39, high:186, noise,
  changing:i=>3*Math.sin(2*Math.PI*(i<250?60:120)*i/1500),
  ambiguous:i=>3*Math.sin(2*Math.PI*60*i/1500)+3*Math.sin(2*Math.PI*120*i/1500)
})) {
  test('withholds '+name,async t=>{
    const f=fixture(t)
    const camera=await f.start()
    for(let i=0;i<=530;i++) f.frame(i,input)
    assert.equal(f.readings.at(-1).status,'unreliable')
    assert.ok(f.readings.every(r=>r.bpm===null))
    camera.stop()
    f.stopped()
  })
}

for (const scenario of ['lighting','clock drift']) {
  test('withholds '+scenario,async t=>{
    const f=fixture(t)
    const camera=await f.start()
    for(let i=0;i<=525;i++) f.frame(i,90,i,scenario==='lighting',scenario==='lighting'?40:50)
    assert.ok(f.readings.every(r=>r.bpm===null))
    camera.stop()
    f.stopped()
  })
}

test('repeated content with advancing timestamps clears a reading and blocks replay',async t=>{
  const f=fixture(t)
  await f.start()
  for(let i=0;i<=500;i++) f.frame(i)
  assert.equal(f.readings.at(-1).bpm,90)
  for(let i=501;i<1200;i++) f.frame(i,90,(i-501)%100)
  assert.equal(f.readings.at(-1).status,'loop')
  assert.equal(f.readings.at(-1).bpm,null)
  f.track.dispatchEvent(new Event('ended'))
  assert.equal(f.states.at(-1),'error')
  f.stopped()
})

test('gaps, reversed timestamps, mute and page exit',async t=>{
  const f=fixture(t)
  await f.start()
  f.frame(0)
  f.frame(20)
  assert.equal(f.readings.at(-1).status,'stale')
  f.frame(21)
  f.frame(19)
  assert.equal(f.readings.at(-1).status,'stale')
  f.frame(22)
  f.track.dispatchEvent(new Event('mute'))
  assert.equal(f.readings.at(-1).status,'stale')
  window.dispatchEvent(new Event('pagehide'))
  f.stopped()
})

test('abort during permission prompt disposes late tracks',async t=>{
  const f=fixture(t)
  const controller=new AbortController()
  const request=Promise.withResolvers()
  f.mediaDevices.getUserMedia=()=>request.promise
  const pending=f.start(controller.signal)
  controller.abort()
  await assert.rejects(pending,{name:'AbortError'})
  request.resolve(f.stream)
  await request.promise
  f.stopped()
})

test('playback failure releases camera',async t=>{
  const f=fixture(t)
  f.video.play=async()=>{throw new Error('play failed')}
  await assert.rejects(f.start(),/play failed/)
  f.stopped()
})

function ovalFixture(t) {
  let callback, stops = 0, tick, now = 0
  const readings = [], states = []
  const track = Object.assign(new EventTarget(), { stop() { stops++ } })
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] }
  const video = {
    videoWidth: 160, videoHeight: 160, readyState: 4,
    play: async () => {}, pause() {},
    requestVideoFrameCallback(fn) { callback = fn; return 1 },
    cancelVideoFrameCallback() { callback = null }
  }
  const pixels = new Uint8ClampedArray(160 * 160 * 4)
  const ctx = { drawImage() {}, getImageData: () => ({ data: pixels }) }
  const mediaDevices = { async getUserMedia() { return stream } }
  const globals = {
    navigator: { mediaDevices }, window: new EventTarget(),
    document: Object.assign(new EventTarget(), { createElement: () => ({ getContext: () => ctx }) }),
    setInterval(fn) { tick = fn; return 1 }, clearInterval() { tick = null },
    performance: { now: () => now }
  }
  for (const [key, value] of Object.entries(globals)) {
    const old = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { configurable: true, value })
    t.after(() => {
      if (old) Object.defineProperty(globalThis, key, old)
      else delete globalThis[key]
    })
  }
  function pushOvalFrame(i, { cx = 80, cy = 78, rMean = 165, gMean = 122, bMean = 95, bgVal = 30, noiseFn = () => 0 } = {}) {
    now = i * 40
    for (let y = 0; y < 160; y++) {
      for (let x = 0; x < 160; x++) {
        const idx = (y * 160 + x) * 4
        const dx = (x - cx) / 36, dy = (y - cy) / 48
        if (dx * dx + dy * dy <= 1) {
          const n = noiseFn()
          pixels[idx] = Math.min(245, Math.max(40, Math.round(rMean + n)))
          pixels[idx + 1] = Math.min(245, Math.max(30, Math.round(gMean + n)))
          pixels[idx + 2] = Math.min(245, Math.max(20, Math.round(bMean + n)))
        } else {
          pixels[idx] = bgVal; pixels[idx + 1] = bgVal; pixels[idx + 2] = bgVal
        }
        pixels[idx + 3] = 255
      }
    }
    callback(now, { mediaTime: i / 25 })
  }
  return {
    start: () => startCamera(video, { onState: s => states.push(s), onReading: r => readings.push(r) }),
    pushOvalFrame, readings, states,
    stopped() { assert.equal(stops, 1); assert.ok(!callback && !tick && !video.srcObject) }
  }
}

test('startCamera yields >=80% readings on held-out realistic synthetic face ovals with HRV and drift', async t => {
  let totalReady = 0, totalExpected = 0, absErrSum = 0
  for (let s = 0; s < 5; s++) {
    const f = ovalFixture(t)
    const cam = await f.start()
    let a = (6000 + s) >>> 0
    const rng = () => {
      a |= 0; a = (a + 0x6d2b79f5) | 0
      let x = Math.imul(a ^ (a >>> 15), 1 | a)
      x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x
      return ((x ^ (x >>> 14)) >>> 0) / 4294967296
    }
    const gauss = () => Math.sqrt(-2 * Math.log(Math.max(1e-12, rng()))) * Math.cos(2 * Math.PI * rng())
    const ar1 = (n, tauSec, std) => {
      const keep = Math.exp(-1 / (25 * tauSec)), kick = std * Math.sqrt(1 - keep * keep)
      let x = gauss() * std; const out = new Float64Array(n)
      for (let i = 0; i < n; i++) { out[i] = x; x = keep * x + kick * gauss() }
      return out
    }
    const N = 625 // 25 s @ 25 fps -> 6 expected readings (20..25 s)
    const room = ar1(N + 1, 4, 0.005)
    const col = ar1(N + 1, 0.3, 0.0018)
    const angle = rng() * Math.PI
    const bpm0 = 64 + s * 10
    let phase = rng() * 2 * Math.PI
    for (let i = 0; i <= N; i++) {
      const sec = i / 25
      const rate = bpm0 + 3.0 * Math.sin(2 * Math.PI * 0.25 * sec) + 2.0 * Math.sin(2 * Math.PI * 0.095 * sec)
      phase += (2 * Math.PI * rate) / (60 * 25)
      const pulse = Math.sin(phase) + 0.25 * Math.sin(2 * phase + 0.4)
      const w = col[i] * Math.cos(angle), gCol = col[i] * Math.sin(angle)
      f.pushOvalFrame(i, {
        cx: 80 + 1.5 * Math.sin(2 * Math.PI * 0.12 * sec),
        cy: 78 + 1.0 * Math.cos(2 * Math.PI * 0.15 * sec),
        rMean: 165 * (1 + room[i] + w - 0.5 * gCol) + 0.10 * pulse + gauss() * 0.3,
        gMean: 122 * (1 + room[i] + gCol) + 0.48 * pulse + gauss() * 0.3,
        bMean: 95 * (1 + room[i] - w - 0.5 * gCol) + 0.07 * pulse + gauss() * 0.3,
        noiseFn: () => (rng() - 0.5) * 3,
      })
    }
    totalExpected += 6
    const ready = f.readings.filter(r => r.status === 'ready' && r.bpm != null)
    totalReady += ready.length
    for (const r of ready) absErrSum += Math.abs(r.bpm - bpm0)
    cam.stop()
    f.stopped()
  }
  assert.ok(totalReady / totalExpected >= 0.8, `end-to-end clean-face yield ${totalReady}/${totalExpected} < 80%`)
  assert.ok(absErrSum / totalReady <= 2.0, `end-to-end MAE ${(absErrSum / totalReady).toFixed(2)} > 2.0 BPM`)
})

test('startCamera rejects static photo, heavy head motion, pure noise, and ambient flicker ovals (0% false accepts)', async t => {
  // 1. Static photo (identical frames -> loop guard)
  {
    const f = ovalFixture(t)
    const cam = await f.start()
    for (let i = 0; i <= 525; i++) f.pushOvalFrame(i)
    assert.ok(f.readings.every(r => r.bpm === null))
    assert.ok(f.readings.some(r => r.status === 'loop'))
    cam.stop()
  }
  // 2. Heavy head motion (rapid lateral jumps > motion threshold)
  {
    const f = ovalFixture(t)
    const cam = await f.start()
    let s = 6100
    const rng = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 2 ** 32 - 0.5 }
    for (let i = 0; i <= 525; i++) {
      f.pushOvalFrame(i, {
        cx: 80 + ((i % 4 < 2) ? -22 : 22),
        gMean: 122 + 2.5 * Math.sin(2 * Math.PI * 84 * (i / 25) / 60),
        noiseFn: () => rng() * 4,
      })
    }
    assert.ok(f.readings.every(r => r.bpm === null))
    cam.stop()
  }
  // 3. Pure noise oval (no pulse)
  {
    const f = ovalFixture(t)
    const cam = await f.start()
    let s = 6200
    const rng = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 2 ** 32 - 0.5 }
    for (let i = 0; i <= 525; i++) {
      f.pushOvalFrame(i, {
        rMean: 165 + rng() * 2,
        gMean: 122 + rng() * 2,
        bMean: 95 + rng() * 2,
        noiseFn: () => rng() * 4,
      })
    }
    assert.ok(f.readings.every(r => r.bpm === null))
    cam.stop()
  }
  // 4. Ambient lighting flicker across both face oval and background margins
  {
    const f = ovalFixture(t)
    const cam = await f.start()
    let s = 6300
    const rng = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 2 ** 32 - 0.5 }
    for (let i = 0; i <= 525; i++) {
      const flk = 4 * Math.sin(2 * Math.PI * 88 * (i / 25) / 60)
      f.pushOvalFrame(i, {
        gMean: 122 + flk,
        bgVal: Math.round(90 + flk),
        noiseFn: () => rng() * 2,
      })
    }
    assert.ok(f.readings.every(r => r.bpm === null))
    cam.stop()
  }
})
