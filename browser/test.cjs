const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const path=require('node:path')
const base='http://127.0.0.1:8754/'
const dir=path.resolve('../.private')
const reference=Number(require('node:fs').readFileSync(path.join(dir,'webtest.bpm'),'utf8'))
assert.ok(reference>=42 && reference<=180)
const requests=[], errors=[]
async function exercise(browser, camera) {
  const page=await browser.newPage({viewport:{width:camera?390:1366,height:camera?844:800}})
  page.on('pageerror',err=>errors.push(String(err)))
  page.context().on('request',request=>{
    if (request.url().startsWith('blob:')) return
    requests.push([request.method(),request.url(),request.postData()])
  })
  await page.addInitScript(()=>{
    window.tracks=[]
    const get=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia=async constraints=>{
      if (constraints.audio!==false) throw Error('Audio requested')
      const stream=await get(constraints)
      window.tracks.push(...stream.getTracks())
      return stream
    }
  })
  await page.goto(base)
  const click=id=>page.click('#'+id)
  const hint=()=>page.innerText('#hint')
  const waitHint=text=>page.waitForFunction(text=>document.querySelector('#hint').innerText.includes(text),text,{timeout:8000})
  async function choose(name) {
    await click(name?'open':'start')
    await click('agree')
    if (name) await page.setInputFiles('#file',path.join(dir,name+'.mp4'))
  }
  async function cleared() {
    assert.equal(await page.innerText('#pulse'),'—')
    assert.equal(await page.innerText('#quality'),'—')
    assert.ok(await page.evaluate(()=>{
      const v=document.querySelector('video')
      return !v.srcObject && !v.getAttribute('src') && !document.querySelector('progress').value &&
        window.tracks.every(t=>t.readyState==='ended') &&
        !document.querySelector('canvas').getContext('2d').getImageData(0,0,800,230).data.some(Boolean)
    }))
  }
  try {
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth && tracks.length===0))
    await page.screenshot({path:path.join(dir,camera?'mobile.png':'desktop.png'),fullPage:true})
    if (camera) {
      await page.selectOption('#method','pos')
      await choose()
      await waitHint('Face in view')
      await click('stop')
      await cleared()
      assert.equal(await page.evaluate(()=>tracks.length),1)
      console.log('mid-scan stop released camera')
      await choose()
    } else {
      for (const [file,reason] of [['empty','Need 20 seconds'],['two','Multiple faces'],['sample1-crf43','Heavy compression']]) {
        await choose(file)
        await waitHint(reason)
        await cleared()
        console.log(file,await hint())
      }
      for (const name of ['NotAllowedError','NotFoundError']) {
        await page.evaluate(name=>navigator.mediaDevices.getUserMedia=()=>Promise.reject(new DOMException('',name)),name)
        await choose()
        await waitHint(name==='NotAllowedError'?'Permission denied':'No available camera')
        await cleared()
        console.log(name,await hint())
      }
      await choose('webtest')
    }
    await page.waitForFunction(()=>document.querySelector('#phase').innerText==='Complete',null,{timeout:50000})
    const pulse=Number(await page.innerText('#pulse'))
    console.log(camera?'camera':'file',await page.innerText('#label'))
    assert.equal(await page.innerText('#label'),camera?'POS':'RhythmFormer')
    assert.ok(Math.abs(pulse-reference)<=2)
    assert.ok(await page.evaluate(()=>tracks.every(t=>t.readyState==='ended')))
    await click('stop')
    await cleared()
  } catch (err) {console.error('last feedback',await hint());throw err}
  finally {await page.close()}
}
;(async()=>{
  const browser=await chromium.launch({channel:'chrome',args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',
    '--use-file-for-fake-video-capture='+path.join(dir,'webtest.y4m')]})
  try {
    const outcomes=await Promise.allSettled([exercise(browser,true),exercise(browser,false)])
    for(const result of outcomes) if(result.status==='rejected') throw result.reason
    assert.deepEqual(errors,[])
    const paths=['','style.css','app.js','signal.js','face.xml','opencv.js','neural.js','ort.wasm.min.js',
      'ort-wasm-simd-threaded.mjs','ort-wasm-simd-threaded.wasm','rhythm.onnx']
    for(const [method,url,body] of requests) {
      assert.equal(method,'GET')
      assert.ok(paths.some(p=>base+p===url),url)
      assert.equal(body,null)
    }
    console.log(requests.length,'static loopback GETs only')
  } finally {await browser.close()}
})()
