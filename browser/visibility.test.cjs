const {test}=require('node:test')
const assert=require('node:assert/strict')
const path=require('node:path')
const {chromium}=require('playwright')

test('hiding clears camera sessions and leaves local video alone',async t=>{
  const browser=await chromium.launch({channel:'chrome',args:[
    '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'
  ]})
  t.after(()=>browser.close())
  const page=await browser.newPage()
  page.setDefaultTimeout(5000)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  // Serve source directly and isolate media lifecycle from frame processing.
  const base='http://127.0.0.1:8754/'
  await page.route('**/*',route=>{
    const url=route.request().url()
    if (!url.startsWith(base)) return route.abort()
    const name=url.slice(base.length)||'index.html'
    if (name==='opencv.js') return route.fulfill({contentType:'application/javascript',
      body:'window.cv={FS_createDataFile(){},CascadeClassifier:class {load(){return true}}}'})
    if (name==='face.xml') return route.fulfill({body:''})
    if (!['index.html','style.css','app.js','signal.js'].includes(name)) return route.abort()
    return route.fulfill({path:path.join(__dirname,'site',name)})
  })
  await page.goto(base)
  await page.evaluate(()=>{
    window.video=document.querySelector('video')
    video.requestVideoFrameCallback=()=>0
    window.tracks=[]
    const media=navigator.mediaDevices, get=media.getUserMedia.bind(media)
    media.getUserMedia=async constraints=>{
      if (constraints.audio!==false) throw Error('Unexpected audio request')
      const stream=await get(constraints)
      tracks.push(...stream.getTracks())
      if (window.delay) await new Promise(resolve=>window.grant=resolve)
      return stream
    }
  })
  const hide=hidden=>page.evaluate(hidden=>{
    Object.defineProperty(document,'hidden',{configurable:true,value:hidden})
    Object.defineProperty(document,'visibilityState',{configurable:true,value:hidden?'hidden':'visible'})
    document.dispatchEvent(new Event('visibilitychange'))
  },hidden)
  async function start() {
    await page.click('#start')
    await page.click('#agree')
  }
  async function idle() {
    assert.equal(await page.innerText('#state'),'Camera off')
    assert.ok(await page.isEnabled('#start'))
    assert.ok(await page.isDisabled('#stop'))
    assert.ok(await page.evaluate(()=>!video.srcObject && !video.hasAttribute('src')))
  }
  await start()
  await page.waitForFunction(()=>document.querySelector('#state').textContent==='Camera on')
  await page.evaluate(()=>{
    document.querySelector('#pulse').textContent='72'
    document.querySelector('#quality').textContent='90'
    document.querySelector('progress').value=12
    document.querySelector('canvas').getContext('2d').fillRect(0,0,1,1)
  })
  await hide(true)
  await idle()
  assert.equal(await page.evaluate(()=>tracks[0].readyState),'ended')
  for (const id of ['pulse','quality']) assert.equal(await page.innerText('#'+id),'—')
  assert.equal(await page.evaluate(()=>document.querySelector('progress').value),0)
  assert.equal(await page.evaluate(()=>document.querySelector('canvas').getContext('2d').getImageData(0,0,1,1).data[3]),0)
  await start()
  await idle()
  await hide(false)
  await idle()
  assert.equal(await page.evaluate(()=>tracks.length),1)

  await page.evaluate(()=>window.delay=true)
  await start()
  await page.waitForFunction(()=>!!window.grant)
  await hide(true)
  await idle()
  await hide(false)
  await idle()
  await page.evaluate(()=>window.delay=false)
  await start()
  await page.waitForFunction(()=>document.querySelector('#state').textContent==='Camera on')
  await page.evaluate(()=>grant())
  await page.waitForFunction(()=>tracks[1].readyState==='ended')
  assert.ok(await page.evaluate(()=>tracks[2].readyState==='live' && video.srcObject.getVideoTracks()[0]===tracks[2]))
  await page.click('#stop')

  // Loop a short synthetic clip so it cannot end during the visibility check.
  const bytes=await page.evaluate(async()=>{
    video.loop=true
    const canvas=document.createElement('canvas')
    const stream=canvas.captureStream(30)
    const recorder=new MediaRecorder(stream,{mimeType:'video/webm'})
    const data=new Promise(resolve=>recorder.ondataavailable=e=>resolve(e.data))
    recorder.start()
    for (let i=0;i<8;i++) {
      canvas.getContext('2d').fillRect(i*10,0,10,10)
      await new Promise(resolve=>setTimeout(resolve,50))
    }
    recorder.stop()
    stream.getTracks()[0].stop()
    return Array.from(new Uint8Array(await (await data).arrayBuffer()))
  })
  await page.click('#open')
  await page.click('#agree')
  await page.setInputFiles('#file',{name:'test.webm',mimeType:'video/webm',buffer:Buffer.from(bytes)})
  await page.waitForFunction(()=>document.querySelector('#state').textContent==='Local video')
  await hide(true)
  assert.ok(await page.evaluate(()=>video.src.startsWith('blob:') && !video.paused))
  await hide(false)
  await page.click('#stop')
  await idle()
  assert.deepEqual(errors,[])
})
