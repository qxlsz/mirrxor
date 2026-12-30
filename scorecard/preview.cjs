// Run with Playwright installed. CHROME may specify a local Chromium executable.
const { chromium } = require('playwright')
const { pathToFileURL } = require('node:url')
const assert = require('node:assert/strict')

async function render() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--disable-breakpad', '--disable-crash-reporter', '--disable-application-cache', '--disable-gpu', '--num-raster-threads=1', '--renderer-process-limit=1'] })
  try {
    const page = await browser.newPage({ deviceScaleFactor: 1.5 })
    for (const width of [320, 390, 768, 961, 1100]) {
      await page.setViewportSize({ width, height: 800 })
      await page.goto(pathToFileURL(__dirname + '/pulse.html').href)
      const trials = await page.locator('.dev tbody tr').count()
      assert.ok(trials >= 12)
      assert.equal(await page.locator('tbody tr').count(), trials * 2 + 4)
      const overflow = await page.evaluate(() => [...document.querySelectorAll('body, section, td, span, th')]
        .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.outerHTML.slice(0, 90)))
      assert.deepEqual(overflow, [], 'Overflow at ' + width + ': ' + overflow)
    }
    await page.screenshot({path: __dirname + '/pulse.png', fullPage: true})
  } finally {
    await browser.close()
  }
}
render().catch(error => {console.error(error); process.exitCode = 1})
