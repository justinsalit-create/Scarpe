// Render venue websites in Chromium and read emails / Instagram links that only appear after JavaScript runs
// (Wix, Squarespace, GoDaddy builders). Reads the homepage plus up to 3 same-site contact/about/catering pages.
// Usage: node tools/render_emails.js urls.json  -> {url: {emails: [], instagram: [], blocked: bool}} on stdout.
// Read only: nothing is clicked, typed or submitted. Pages showing a bot check are recorded as blocked and left.
const { chromium } = require('playwright');
const fs = require('fs');

const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}/g;
const CONTACT = /contact|about|catering|event|private|reach|info|location|visit|find-us/i;
const BLOCK = /just a moment|verify you are human|attention required|access denied|checking your browser/i;

function host(u) { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } }

async function read(page, url) {
  const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 25000 });
  await page.waitForTimeout(3000);
  return page.evaluate(() => {
    const links = [...document.querySelectorAll('a[href]')].map(a => a.href);
    let text = document.body ? document.body.innerText : '';
    for (const f of document.querySelectorAll('iframe')) {
      try { if (f.contentDocument && f.contentDocument.body) text += '\n' + f.contentDocument.body.innerText; } catch (e) {}
    }
    return { links, text: text.slice(0, 200000), status: 0 };
  }).then(r => ({ ...r, status: resp ? resp.status() : 0, final: page.url() }));
}

(async () => {
  const urls = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36' });
  const out = {};
  for (const url of urls) {
    const page = await ctx.newPage();
    const res = { emails: new Set(), instagram: new Set(), blocked: false };
    try {
      const first = await read(page, url);
      if (BLOCK.test(first.text) && first.text.length < 1500) { res.blocked = true; }
      else {
        const pages = [first];
        const h = host(first.final);
        const more = [...new Set(first.links.filter(l => host(l) === h && CONTACT.test(new URL(l).pathname)))].slice(0, 3);
        for (const l of more) { try { pages.push(await read(page, l)); } catch (e) {} }
        for (const p of pages) {
          for (const m of (p.text.match(EMAIL) || [])) res.emails.add(m.toLowerCase());
          for (const l of p.links) {
            if (/^mailto:/i.test(l)) res.emails.add(decodeURIComponent(l.slice(7).split('?')[0]).trim().toLowerCase());
            const ig = l.match(/instagram\.com\/([A-Za-z0-9._]{2,30})/i);
            if (ig) res.instagram.add('https://www.instagram.com/' + ig[1].toLowerCase() + '/');
          }
        }
      }
    } catch (e) { /* unreachable site: no data */ }
    finally { await page.close(); }
    out[url] = { emails: [...res.emails], instagram: [...res.instagram], blocked: res.blocked };
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
