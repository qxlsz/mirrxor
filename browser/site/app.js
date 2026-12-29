import {pos, deviation, spectrum, resample} from './signal.js'

const $ = id=>document.getElementById(id)
const video = document.querySelector('video')
const dialog = document.querySelector('dialog')
const progress = document.querySelector('progress')
const plot = document.querySelector('canvas').getContext('2d')
const context = size=>{
  const el = document.createElement('canvas')
  el.width = el.height = size
  return el.getContext('2d',{willReadFrequently:true})
}
const source = context(1), small = context(1), patch = context(128)
let current, useCamera, detector
const local = location.origin==='http://127.0.0.1:8754'
if (!local) $('method').options[1].disabled = true
else $('method').value = 'neural'
function method() {
  $('label').textContent = $('method').value==='pos' ? 'POS' : 'RhythmFormer'
}
method()
$('method').onchange = method

async function prepare() {
  const cv = await window.cv
  const response = await fetch('face.xml')
  if (!response.ok) throw Error()
  cv.FS_createDataFile('/', 'face.xml', new Uint8Array(await response.arrayBuffer()), true, false)
  detector = new cv.CascadeClassifier()
  if (!detector.load('face.xml')) throw Error()
  return cv
}

function feedback(text) {
  if ($('hint').textContent!==text) $('hint').textContent=text
}

function release(s) {
  if (s.callback) video.cancelVideoFrameCallback(s.callback)
  clearTimeout(s.timeout)
  s.stream?.getTracks().forEach(track=>track.stop())
  video.onended = video.onerror = null
  video.pause()
  video.srcObject = null
  video.removeAttribute('src')
  video.load()
  if (s.url) URL.revokeObjectURL(s.url)
  for (const ctx of [source,small,patch]) ctx.canvas.width=ctx.canvas.width
  s.samples.length=0
  s.stream=s.url=s.fixed=s.box=null
  document.querySelector('.stage').classList.remove('active')
  $('state').textContent='Camera off'
}

function stop(reason) {
  const s=current
  current=null
  if (s) {
    release(s)
    s.worker?.terminate()
  }
  $('file').value=''
  $('start').disabled=$('open').disabled=$('method').disabled=false
  $('stop').disabled=true
  $('pulse').textContent=$('quality').textContent='—'
  $('phase').textContent='Warmup'
  plot.clearRect(0,0,800,230)
  $('empty').hidden=false
  progress.value=0
  $('time').textContent='0 / 20 s'
  method()
  feedback(reason || 'Choose a source to begin')
}

function draw(trace) {
  const dev=deviation(trace)
  plot.clearRect(0,0,800,230)
  if (!(dev>1e-7)) return
  $('empty').hidden=true
  plot.beginPath()
  trace.forEach((v,i)=>plot.lineTo(i*800/599,115-32*v/dev))
  plot.strokeStyle='#14785c'
  plot.lineWidth=3
  plot.stroke()
}

function result(trace,label) {
  const {quality,bpm}=spectrum(trace)
  $('phase').textContent=bpm ? 'Complete' : 'No reliable estimate'
  $('label').textContent=label
  $('quality').textContent=Math.round(quality*100)
  $('pulse').textContent=bpm || '—'
  draw(trace)
  feedback(bpm ? 'Study complete · Stop to clear' : 'Weak signal · Stop and retry in even light')
}

function analyze(s) {
  if (s.samples.length<300) return stop('Too few frames · Try 30 fps')
  if (s.motion>s.samples.length*.05) return stop('Too much motion · Hold still')
  const {frames,colors}=resample(s.samples,s.neural)
  release(s)
  const trace=pos(colors)
  if (deviation(trace)<.0001) return stop('Too little color variation for a reading')
  if (!frames) return result(trace,'POS')
  $('phase').textContent='Analyzing'
  feedback('Running RhythmFormer locally…')
  const fallback=()=>{
    if (current!==s) return
    clearTimeout(s.timeout)
    s.worker?.terminate()
    result(trace,'POS · fallback')
    feedback('Neural model unavailable · POS fallback')
  }
  try {
    s.worker=new Worker('neural.js')
    s.timeout=setTimeout(fallback,120000)
    s.worker.onerror=fallback
    s.worker.onmessage=({data})=>{
      if (current!==s) return
      if (data.error?.includes('Flat prediction')) return stop('No usable neural signal · Try again')
      if (data.error) return fallback()
      if (data.progress) feedback('Analyzing · '+data.progress+' of 4')
      if (data.wave) {
        clearTimeout(s.timeout)
        s.worker.terminate()
        result(data.wave,'RhythmFormer')
      }
    }
    s.worker.postMessage({frames},[frames.buffer])
  } catch { fallback() }
}

function locate(s,w,h) {
  const {cv}=s
  small.drawImage(source.canvas,0,0,small.canvas.width,small.canvas.height)
  const image=cv.imread(small.canvas), gray=new cv.Mat(), faces=new cv.RectVector()
  try {
    cv.cvtColor(image,gray,cv.COLOR_RGBA2GRAY)
    cv.equalizeHist(gray,gray)
    detector.detectMultiScale(gray,faces,1.15,5,0,new cv.Size(30,30))
    if (faces.size()>1) return {error:'Multiple faces · Use a solo video'}
    if (!faces.size()) return {hint:'Center one face in even light'}
    const face=faces.get(0), scale=w/small.canvas.width
    const box=[face.x,face.y,face.width,face.height].map(x=>x*scale)
    const [x,y,a,b]=box
    if (a<Math.max(64,Math.min(w,h)*.2)) return {hint:'Move closer to the camera'}
    if (Math.abs(x+a/2-w/2)>w*.27 || Math.abs(y+b/2-h/2)>h*.3)
      return {hint:'Move your face toward the center'}
    if (s.box && box.some((v,i)=>Math.abs(v-s.box[i])>s.box[2]*.21))
      return {error:'Face moved · Hold still and retry'}
    s.box=s.box ? box.map((v,i)=>.75*s.box[i]+.25*v) : box
    s.fixed ||= [Math.max(0,x-a/4),Math.max(0,y-b/4),
      Math.min(w,x+1.25*a),Math.min(h,y+1.25*b)]
    return {}
  } finally {
    image.data.fill(0)
    gray.data.fill(0)
    image.delete()
    gray.delete()
    faces.delete()
  }
}

function sample(s,t) {
  const [x,y,a,b]=s.box
  const rgb=[0,0,0]
  for (const [i,j,width,height] of [[.28,.13,.44,.17],[.15,.55,.26,.17],[.59,.55,.26,.17]]) {
    const pixels=source.getImageData(x+i*a,y+j*b,width*a,height*b).data
    for (let c=0;c<3;c++) {
      let total=0
      for (let k=c;k<pixels.length;k+=4) total+=pixels[k]
      rgb[c]+=total*4/(3*pixels.length)
    }
  }
  let crop
  if (s.neural) {
    const [l,u,r,d]=s.fixed
    patch.drawImage(source.canvas,l,u,r-l,d-u,0,0,128,128)
    const data=patch.getImageData(0,0,128,128).data
    crop=new Uint8Array(128*128*3)
    for (let i=0,j=0;i<data.length;i+=4) {
      crop[j++]=data[i]
      crop[j++]=data[i+1]
      crop[j++]=data[i+2]
    }
  }
  return {t,rgb,crop}
}

// Approximate the reference 8-pixel discontinuity check on a native-resolution tile.
function blocky(w,h) {
  const size=Math.min(256,Math.floor(Math.min(w,h)/8)*8)
  const data=source.getImageData(8*Math.floor((w-size)/16),8*Math.floor((h-size)/16),size,size).data
  for (const stride of [4,size*4]) {
    let all=0, edge=0
    for (let j=0; j<size; j++) {
      const offset=j*(stride===4 ? size*4 : 4)+1
      for (let i=1; i<size; i++) {
        const k=offset+i*stride
        const delta=Math.abs(data[k]-data[k-stride])
        all+=delta
        if (i%8===0) edge+=delta
      }
    }
    if (edge/(size/8-1)/size-all/(size-1)/size>3) return true
  }
  return false
}

function frame(s,time) {
  const w=video.videoWidth, h=video.videoHeight
  if (!w || !h) return
  if (!s.width) {
    if (Math.min(w,h)<120 || w*h>9000000) return stop('Use a 480p or 720p video')
    if (s.bytes && Number.isFinite(video.duration) && s.bytes*8/video.duration/30/w/h<.005)
      return stop('Heavy compression · Use a higher bitrate video')
    s.width=source.canvas.width=w
    source.canvas.height=h
    small.canvas.width=Math.round(360*w/Math.max(w,h))
    small.canvas.height=Math.round(360*h/Math.max(w,h))
  }
  if (w!==s.width || h!==source.canvas.height) return stop('Video size changed · Retry')
  const last=s.samples.at(-1)
  if (last && time-s.origin-last.t<1/45) return
  source.drawImage(video,0,0)
  if (time>=s.next) {
    if (blocky(w,h)) return stop('Blocky video · Use less compression')
    const {error,hint}=locate(s,w,h)
    if (error) return stop(error)
    s.next=time+.12
    s.hint=hint
  }
  if (s.hint) {
    feedback(s.hint)
    if (last && time-s.origin-last.t>.21) return stop('Face lost · Keep one face in view')
    return
  }
  if (!last) s.origin=time
  const t=time-s.origin
  if (last && t-last.t>.21) return stop('Frame gap · Retry with smoother video')
  const item=sample(s,t)
  if (item.rgb[1]<22 || item.rgb[1]>247) return stop('Check lighting · Avoid darkness or glare')
  if (last && item.rgb.some((v,i)=>Math.abs(v-last.rgb[i])>5)) s.motion++
  s.samples.push(item)
  feedback('Face in view · Hold still')
  progress.value=Math.min(20,t)
  $('time').textContent=Math.floor(t)+' / 20 s'
  if (t>=19.90) {
    progress.value=20
    $('time').textContent='20 / 20 s'
    return analyze(s)
  }
  if (t>=1.6 && s.samples.length%6===0) {
    $('phase').textContent='Sampling'
    if (s.neural) $('label').textContent='POS · live'
    draw(pos(resample(s.samples,false).colors.slice(0,Math.round(t*30))))
  }
}

function stopHiddenCamera() {
  if (!document.hidden || !current?.camera) return false
  stop('Camera stopped while hidden · Select Start camera to restart')
  return true
}

let ready
async function begin(file) {
  const s=current={camera:!file,samples:[],motion:0,neural:$('method').value==='neural',next:0,bytes:file?.size}
  if (stopHiddenCamera()) return
  $('start').disabled=$('open').disabled=$('method').disabled=true
  $('stop').disabled=false
  feedback('Preparing face detector…')
  try {
    if (!video.requestVideoFrameCallback) return stop('Use a current browser with video frame support')
    s.cv=await (ready ||= prepare())
    if (s!==current || stopHiddenCamera()) return
    if (file) {
      s.url=URL.createObjectURL(file)
      video.src=s.url
    } else {
      if (!navigator.mediaDevices?.getUserMedia) return stop('Camera unavailable · Use HTTPS or open video')
      feedback('Waiting for camera permission…')
      const stream=await navigator.mediaDevices.getUserMedia({
        video:{facingMode:'user',width:{ideal:640},height:{ideal:480},frameRate:{ideal:30,max:30}},audio:false
      })
      if (s!==current) return stream.getTracks().forEach(track=>track.stop())
      s.stream=stream
      if (stopHiddenCamera()) return
      video.srcObject=stream
      stream.getVideoTracks()[0].onended=()=>{if (current===s && s.stream) stop('Camera disconnected')}
    }
    video.onerror=()=>{if(current===s) stop('Cannot decode video · Try H.264 MP4')}
    video.onended=()=>{if(current===s) stop('Need 20 seconds with one face visible')}
    video.classList.toggle('camera',!file)
    await video.play()
    if (s!==current) return
    $('state').textContent=file?'Local video':'Camera on'
    document.querySelector('.stage').classList.add('active')
    feedback('Center one face in view')
    s.timeout=setTimeout(()=>{if(current===s) stop('Timed out · Keep one face in view')},50000)
    const next=(_,meta)=>{
      if (s!==current || (!s.stream && !s.url)) return
      try {
        frame(s,meta.mediaTime)
        if (s===current && (s.stream || s.url)) s.callback=video.requestVideoFrameCallback(next)
      } catch { stop('Unable to process frames · Try a different source') }
    }
    s.callback=video.requestVideoFrameCallback(next)
  } catch (err) {
    if (s!==current) return
    if (!s.cv) return stop('Detector unavailable · Reload the page')
    stop(file?'Cannot decode video · Try H.264 MP4':err.name==='NotAllowedError'?
      'Permission denied · Allow camera access or open video':'No available camera · Open a video')
  }
}

function prompt(camera) {
  useCamera=camera
  $('consent').textContent=camera?'Your browser may ask for camera access.':'Choose a local file after confirming consent.'
  dialog.showModal()
}
$('start').onclick=()=>prompt(true)
$('open').onclick=()=>prompt(false)
$('cancel').onclick=()=>dialog.close()
$('agree').onclick=()=>{
  dialog.close()
  if (useCamera) begin()
  else $('file').click()
}
$('file').onchange=()=>{
  const file=$('file').files[0]
  $('file').value=''
  if (file) begin(file)
}
$('stop').onclick=()=>stop()
document.addEventListener('visibilitychange',stopHiddenCamera)
window.addEventListener('pagehide',()=>stop())
