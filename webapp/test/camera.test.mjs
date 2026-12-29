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
