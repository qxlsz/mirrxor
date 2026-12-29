const { chromium } = require('playwright')
const fs = require('node:fs')
const assert = require('node:assert/strict')
;(async ()=>{
 const browser = await chromium.launch({channel:'chrome'})
 try {
 const page = await browser.newPage()
 page.on('console',m=>console.log(m.text()))
 page.on('pageerror',console.error)
 await page.route('**/parity.rgb',route=>route.fulfill({path:'../.private/rhythm.rgb'}))
 await page.goto('http://127.0.0.1:8754/')
 const {wave, ...timing} = await page.evaluate(async ()=>{
   const frames = new Uint8Array(await (await fetch('parity.rgb')).arrayBuffer())
   return new Promise((resolve,reject)=>{
     const worker = new Worker('neural.js')
     worker.onerror = e=>reject(Error(e.message))
     worker.onmessage=({data})=>{
       if(data.error) reject(Error(data.error))
       if(data.progress) console.log('chunk',data.progress)
       if(data.wave) resolve({...data,wave:Array.from(data.wave)})
     }
     worker.postMessage({frames},[frames.buffer])
   })
 })
 const ref=fs.readFileSync('../.private/rhythm.txt','utf8').trim().split(/\s+/).map(Number)
 const diff=ref.map((v,i)=>Math.abs(v-wave[i]))
 const rmse=Math.sqrt(diff.reduce((s,x)=>s+x*x,0)/diff.length)
 const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0)
 const cosine=dot(ref,wave)/Math.sqrt(dot(ref,ref)*dot(wave,wave))
 console.log({timing,rmse,max:Math.max(...diff),cosine})
 assert.equal(wave.length,600)
 assert.ok(rmse<0.01 && cosine>0.9999)
 } finally { await browser.close() }
})()
