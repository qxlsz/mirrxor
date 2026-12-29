// MirrXor v0.2, 30 Hz grid. Interpolate colors and use nearest frames for ONNX.
export function resample(samples, neural) {
  const colors = []
  const frames = neural ? new Uint8Array(600*128*128*3) : null
  let j = 0
  for (let i=0; i<600; i++) {
    const t = i/30
    while (j+1<samples.length && samples[j+1].t<=t) j++
    const a = samples[j], b = samples[j+1] || a
    const w = a===b ? 0 : (t-a.t)/(b.t-a.t)
    colors.push(a.rgb.map((v,k)=>v+(b.rgb[k]-v)*w))
    if (frames) frames.set((w<=.5?a:b).crop,i*128*128*3)
  }
  return {colors,frames}
}

const mean = x=>x.reduce((s,v)=>s+v,0)/x.length
export function deviation(x) {
  const m = mean(x)
  return Math.sqrt(mean(x.map(v=>(v-m)**2)))
}

export function pos(colors) {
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

export function spectrum(wave) {
  const m = mean(wave)
  const x = wave.map((v,i)=>(v-m)*(.5-.5*Math.cos(2*Math.PI*i/(wave.length-1))))
  const power = []
  for (let bpm=42; bpm<=180; bpm++) {
    let re=0, im=0
    for (let i=0; i<x.length; i++) {
      const angle = 2*Math.PI*i*bpm/1800
      re += x[i]*Math.cos(angle)
      im += x[i]*Math.sin(angle)
    }
    power.push(re*re+im*im)
  }
  let peak=0
  for (let i=6; i<power.length; i++) peak=Math.max(peak,mean(power.slice(i-6,i+1))*7)
  const quality = peak/Math.max(1e-14,mean(power)*power.length)
  const bpm = power.indexOf(Math.max(...power))+42
  return {quality, bpm:quality>=.18 ? bpm : null}
}
