// Dedicated worker so Stop can discard the whole inference heap immediately.
importScripts('ort.wasm.min.js')
ort.env.wasm.numThreads = 1
ort.env.wasm.wasmPaths = new URL('.', location.href).href

onmessage = async ({data: {frames}}) => {
  try {
    const begin = performance.now()
    const session = await ort.InferenceSession.create('rhythm.onnx', {executionProviders: ['wasm']})
    const loaded = performance.now()
    let sum = 0, squares = 0
    for (const v of frames) {
      sum += v
      squares += v*v
    }
    const mean = sum/frames.length
    const sd = Math.max(1e-6, Math.sqrt(squares/frames.length - mean*mean))
    const plane = 128*128
    const input = new Float32Array(160*3*plane)
    const wave = new Float64Array(600)
    let end = 0
    const timings = []
    for (const start of [0,147,293,440]) {
      const before = performance.now()
      for (let t=0; t<160; t++) {
        for (let p=0; p<plane; p++) {
          for (let c=0; c<3; c++) {
            input[(t*3+c)*plane+p] = (frames[((start+t)*plane+p)*3+c]-mean)/sd
          }
        }
      }
      const result = await session.run({frames: new ort.Tensor('float32', input, [1,160,3,128,128])})
      const y = result.wave.data
      const avg = y.reduce((s,v)=>s+v,0)/160
      const dev = Math.sqrt(y.reduce((s,v)=>s+(v-avg)**2,0)/160)
      if (!Number.isFinite(dev) || dev<1e-6) throw Error('Flat prediction')
      for (let i=0; i<160; i++) {
        const w = i+start < end ? (i+1)/(end-start+1) : 1
        wave[start+i] = w*(y[i]-avg)/dev + (1-w)*wave[start+i]
      }
      end = start+160
      timings.push(performance.now()-before)
      postMessage({progress:timings.length})
    }
    postMessage({wave, timings, load:loaded-begin, total:performance.now()-begin})
  } catch (err) {
    postMessage({error:String(err)})
  }
}
