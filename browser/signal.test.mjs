import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import test from 'node:test'

// Load the same browser ES module on Node versions that default .js to CommonJS.
const source = await readFile(new URL('./site/signal.js', import.meta.url))
const {pos, resample, spectrum, deviation} = await import('data:text/javascript;base64,' + source.toString('base64'))

test('resampling and POS recover a known frequency from synthetic colors', () => {
  const samples = Array.from({length:501}, (_,i) => ({
    t:i/25, rgb:[160,120+Math.sin(2*Math.PI*1.4*i/25),90]
  }))
  const {colors, frames} = resample(samples, false)
  assert.equal(frames, null)
  assert.equal(colors.length, 600)
  const wave = pos(colors)
  assert.ok(deviation(wave) > .0001)
  assert.equal(spectrum(wave).bpm, 84)
})

test('constant colors give no pulse', () => {
  const wave = pos(Array.from({length:600}, () => [160,120,90]))
  assert.equal(deviation(wave), 0)
  assert.deepEqual(spectrum(wave), {quality:0, bpm:null})
})
