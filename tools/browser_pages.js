// Real-browser render of venue sites a plain fetch could not read (failed, blocked or JS-built).
// Usage: node tools/browser_pages.js urls.json -> {url: {status, final, pages: [[url, html], ...]}} on stdout.
// Homepage plus up to 5 same-site contact/catering/private-events/about pages. A bot challenge is recorded as
// bot_blocked and left: never waited out or solved. Nothing is ever submitted.
const { chromium } = require('playwright');
const fs = require('fs');
const HINT = /contact|catering|private|event|about|inquir|enquir|reach|connect|book|party|parties/i;
function host(u) { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } }

(async () => {
  const urls = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36' });
  const out = {};
  const grab = async (page, u) => {
    const resp = await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 25000 });
    await page.waitForTimeout(3000);
    const text = await page.evaluate(() => document.body ? document.body.innerText : '');
    const blocked = /just a moment|verify you are human|attention required|access denied|checking your browser/i.test(text) && text.length < 1500;
    let html = await page.content();
    for (const f of page.frames()) { try { if (f !== page.mainFrame()) html += await f.content(); } catch (e) {} }
    return { code: resp ? resp.status() : 0, final: page.url(), html: html.slice(0, 600000), blocked };
  };
  for (const url of urls) {
    const page = await ctx.newPage();
    try {
      const h = await grab(page, url);
      if (h.code === 404 || h.code === 410) { out[url] = { status: 'dead', final: h.final, pages: [] }; continue; }
      if (h.blocked) { out[url] = { status: 'bot_blocked', final: h.final, pages: [] }; continue; }
      const pages = [[h.final, h.html]];
      const links = await page.evaluate(() => [...document.querySelectorAll('a[href]')].map(a => [a.href, a.innerText || '']));
      const want = [...new Set(links.filter(([href, t]) => host(href) === host(h.final) && (HINT.test(href) || HINT.test(t))).map(([href]) => href.split('#')[0]))].slice(0, 5);
      for (const u of want) {
        try { const p = await grab(page, u); if (!p.blocked) pages.push([p.final, p.html]); } catch (e) {}
      }
      out[url] = { status: 'ok', final: h.final, pages };
    } catch (e) {
      out[url] = { status: /ERR_NAME_NOT_RESOLVED|ERR_CONNECTION_REFUSED/.test(String(e)) ? 'dead' : 'failed', final: url, pages: [] };
    } finally {
      await page.close();
    }
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
