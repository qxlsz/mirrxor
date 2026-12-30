// Experimental POS only. Fixed alignment guides in the intrinsic video frame.
// No detector, learned ranker, frame storage, or network access.
const rois = [[.445,.26,.11,.085], [.383,.495,.075,.105], [.542,.495,.075,.105]]
const GAP = 550
const SIZE = 160

// Adapted from browser/site/signal.js, 48-sample overlapping POS at 30 Hz.
const mean = x=>x.reduce((s,v)=>s+v,0)/x.length
function deviation(x) {
  const m = mean(x)
  return Math.sqrt(mean(x.map(v=>(v-m)**2)))
}

function pos(colors) {
  const out = new Float64Array(colors.length)
  for (let i=0; i+48<=colors.length; i++) {
    const block = colors.slice(i,i+48)
    const avg = [0,1,2].map(k=>Math.max(1,mean(block.map(c=>c[k]))))
    const s=[], d=[]
    for (const c of block) {
      const [r,g,b] = c.map((v,k)=>v/avg[k])
      s.push(g-b)
      d.push(g+b-2*r)
    }
    const scale = deviation(s)/Math.max(1e-9,deviation(d))
    const m = mean(s)+scale*mean(d)
    for (let k=0; k<48; k++) out[i+k] += (s[k]+scale*d[k]-m)/48
  }
  return out
}

// Search beyond the accepted band so interference cannot win at a cut-off.
function peak(wave) {
  const m = mean(wave)
  const x = wave.map((v,i) => (v-m)*(.5-.5*Math.cos(2*Math.PI*i/(wave.length-1))))
  const power = []
  for (let bpm=30; bpm<=210; bpm++) {
    const angle = Math.PI*bpm/900
    const c = Math.cos(angle), s = Math.sin(angle)
    let re=0, im=0
    for (const v of x) [re,im] = [v+c*re-s*im, s*re+c*im]
    power.push(re*re+im*im)
  }
  const best = Math.max(...power)
  const k = power.indexOf(best)
  const total = power.reduce((a,b)=>a+b,0)
  const rival = Math.max(...power.filter((_,i)=>Math.abs(i-k)>10))
  if (best < 1.6*rival || best < .09*total || best <= 0) return null
  return k+30
}

function estimate(samples, end) {
  if (samples.length < 300) return null
  const waves = rois.map((_,r) => {
    let j = 0
    const colors = Array.from({length:600}, (_,i) => {
      const t = end-20000+i*1000/30
      while (j+1<samples.length && samples[j+1].t<t) j++
      const a = samples[j], b = samples[j+1]
      const w = (t-a.t)/(b.t-a.t)
      return a.colors[r].map((v,k)=>v+w*(b.colors[r][k]-v))
    })
    return pos(colors)
  })
  const pooled = waves[0].map((_,i)=>mean(waves.map(x=>x[i])))
  const amp = deviation(pooled)
  if (amp < .0001 || amp > .04 || amp < .65*mean(waves.map(deviation))) return null
  const bpm = peak(pooled)
  if (!bpm || bpm < 55 || bpm > 165) return null
  const agrees = x => Math.abs(peak(x)-bpm)<=5
  // Reject periodic lighting seen away from the guided face area too.
  let j = 0
  const background = Array.from({length:600}, (_,i)=>{
    const t = end-20000+i*1000/30
    while (j+1<samples.length && samples[j+1].t<t) j++
    return samples[j].background
  })
  if (deviation(background)>.1 && agrees(background)) return null
  if (!agrees(pooled.slice(0,300)) || !agrees(pooled.slice(300))) return null
  if (waves.filter(agrees).length < 2) return null
  return {bpm, trace:Array.from(pooled, v=>Math.max(-1,Math.min(1,v/(3*amp))))}
}

function sample(ctx,video) {
  ctx.drawImage(video,0,0,SIZE,SIZE)
  const pixels = ctx.getImageData(0,0,SIZE,SIZE).data
  let hash = 2166136261
  const colors = []
  for (const box of rois) {
    const [x,y,w,h] = box.map(v=>Math.round(v*SIZE))
    const rgb = [0,0,0]
    let count = 0
    for (let i=y;i<y+h;i++) for (let j=x;j<x+w;j++) {
      const p = (i*SIZE+j)*4
      const r=pixels[p], g=pixels[p+1], b=pixels[p+2]
      hash = Math.imul(hash ^ ((r<<16)|(g<<8)|b), 16777619)
      // Exclude clipped, dark and neutral areas. This cannot establish face presence.
      if (r>=250 || g<25 || b<15 || r<=g || r<=b+5) continue
      rgb[0]+=r
      rgb[1]+=g
      rgb[2]+=b
      count++
    }
    if (count < w*h*.7) return null
    colors.push(rgb.map(v=>v/count))
  }
  let background = 0
  for (let i=0;i<SIZE;i++) {
    for (const x of [8,16,143,151]) background += pixels[4*(i*SIZE+x)+1]
  }
  return {colors,hash,background:background/(4*SIZE)}
}

export async function startCamera(video,{onState=()=>{},onReading=()=>{},signal}={}) {
  signal?.throwIfAborted()
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE
  const ctx = canvas.getContext('2d',{willReadFrequently:true})
  const native = !!video.requestVideoFrameCallback
  const samples = [], history = new Map()
  let stream, track, handle, timer, closed=false, last, published, previousStatus
  const lifetime = new AbortController()

  function publish(status, result) {
    if (status !== 'ready' && previousStatus === status) return
    previousStatus = status
    onReading({timestampMs:Date.now(),rois,status,bpm:null,trace:[],...result})
  }
  function reset(status='stale') {
    samples.length = 0
    last = published = undefined
    publish(status)
  }
  function finish(state) {
    if (closed) return
    closed = true
    lifetime.abort()
    signal?.removeEventListener('abort',stop)
    clearInterval(timer)
    if (handle != null) {
      if (native) video.cancelVideoFrameCallback(handle)
      else cancelAnimationFrame(handle)
    }
    stream?.getTracks().forEach(t=>t.stop())
    if (stream && video.srcObject === stream) {
      video.pause()
      video.srcObject = null
    }
    canvas.width = 0
    history.clear()
    reset('stopped')
    onState(state)
  }
  function stop() { finish('stopped') }
  function schedule() {
    if (!closed) handle = native ? video.requestVideoFrameCallback(frame) : requestAnimationFrame(frame)
  }
  function frame(now,meta) {
    if (closed) return
    try {
      const t = (meta?.mediaTime ?? video.currentTime)*1000
      if (video.srcObject !== stream || track.readyState === 'ended') return finish('error')
      if (document.hidden || track.muted || video.readyState < 2 || !Number.isFinite(t)) return reset()
      if (!native && last?.t === t) return
      if (last && (t<=last.t || t-last.t>GAP || now-last.now>GAP)) return reset()
      const data = sample(ctx,video)
      if (!data) return reset('unreliable')
      // Keep only compact fingerprints for two minutes at 30 fps. Retain
      // across resets so another pass through a replay stays suppressed.
      const repeated = history.has(data.hash)
      history.delete(data.hash)
      history.set(data.hash,true)
      if (history.size>3600) history.delete(history.keys().next().value)
      if (repeated) return reset('loop')
      const first = samples[0]
      if (first && Math.abs((t-first.t)-(now-first.now))>GAP) return reset()
      if (last && data.colors.some((rgb,i)=>rgb.some((v,k)=>Math.abs(v-last.colors[i][k])>20))) {
        return reset('unreliable')
      }
      last = {t,now,colors:data.colors,background:data.background}
      samples.push(last)
      while (samples.length>1 && samples[1].t<=t-20000) samples.shift()
      if (t-samples[0].t<20000) return publish('warming')
      if (published != null && t-published<1000) return
      published = t
      const result = estimate(samples,t)
      publish(result ? 'ready' : 'unreliable',result)
    } catch {
      finish('error')
    } finally {
      schedule()
    }
  }

  const options = {signal:lifetime.signal}
  const cancelled = new Promise((_,reject) => {
    lifetime.signal.addEventListener('abort',()=>reject(lifetime.signal.reason),{once:true})
  })
  signal?.addEventListener('abort',stop,{once:true})
  try {
    onState('starting')
    if (!ctx || !navigator.mediaDevices?.getUserMedia) throw new Error('Camera unavailable. Use HTTPS or localhost.')
    const request = navigator.mediaDevices.getUserMedia({
      audio:false,video:{facingMode:'user',frameRate:{ideal:30,max:30}}
    }).then(s=>{
      if (closed) s.getTracks().forEach(t=>t.stop())
      else stream = s
    })
    await Promise.race([request,cancelled])
    lifetime.signal.throwIfAborted()
    track = stream.getVideoTracks()[0]
    track.addEventListener('ended',()=>finish('error'),options)
    track.addEventListener('mute',()=>reset(),options)
    document.addEventListener('visibilitychange',()=>reset(),options)
    window.addEventListener('pagehide',stop,options)
    video.muted = video.playsInline = true
    video.srcObject = stream
    await Promise.race([video.play(),cancelled])
    lifetime.signal.throwIfAborted()
    timer = setInterval(()=>{
      if (last && performance.now()-last.now>GAP) reset()
    },100)
    schedule()
    onState('running')
    return {stop}
  } catch (error) {
    finish('error')
    throw error
  }
}
