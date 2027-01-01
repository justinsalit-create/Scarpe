// One real-browser render of a public listing page whose list is built in the browser.
// Usage: node tools/render_page.js <url> <user-agent> -> rendered HTML on stdout (empty on a bot check or error).
// One page view, no clicks, nothing submitted. A bot challenge is left, never waited out or solved.
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  try {
    const ctx = await browser.newContext({ userAgent: process.argv[3] || 'foodcontacts-research/1.0' });
    const page = await ctx.newPage();
    const resp = await page.goto(process.argv[2], { waitUntil: 'networkidle', timeout: 60000 });
    await page.waitForTimeout(5000);
    const text = await page.evaluate(() => document.body ? document.body.innerText : '');
    const blocked = /just a moment|verify you are human|attention required|access denied|checking your browser/i.test(text) && text.length < 1500;
    if (resp && resp.status() < 400 && !blocked) process.stdout.write(await page.content());
  } catch (e) {
    process.stderr.write(String(e));
  } finally {
    await browser.close();
  }
})();
