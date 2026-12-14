// Real-browser recheck of contact-form URLs that a plain fetch couldn't judge (bot-blocked or JS-built).
// Usage: node tools/form_check.js urls.json   -> prints {url: [status, final_url]} on stdout.
// Status: working / no_form / dead / bot_blocked / wrong_page. Nothing is ever submitted.
const { chromium } = require('playwright');
const fs = require('fs');

const PROVIDERS = /jotform\.com|wufoo\.com|typeform\.com|docs\.google\.com\/forms|hsforms|hubspot|formstack|cognitoforms|123formbuilder|tally\.so|paperform|forms\.office\.com|getform|formspree|usebasin/i;

function root(u) { try { const h = new URL(u).hostname.replace(/^www\./, ''); return h.split('.').slice(-2).join('.'); } catch { return ''; } }

(async () => {
  const urls = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36' });
  const out = {};
  for (const url of urls) {
    const page = await ctx.newPage();
    try {
      const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 25000 });
      await page.waitForTimeout(3500);
      const code = resp ? resp.status() : 0;
      const final = page.url();
      const text = (await page.evaluate(() => document.body ? document.body.innerText : '')).slice(0, 5000);
      if (code === 404 || code === 410) { out[url] = ['dead', final]; continue; }
      const found = await page.evaluate((prov) => {
        const re = new RegExp(prov, 'i');
        const docs = [document];
        for (const f of document.querySelectorAll('iframe')) {
          if (re.test(f.src || '')) return true;
          try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) {}
        }
        for (const d of docs) {
          if (d.querySelector('textarea')) return true;
          for (const form of d.querySelectorAll('form')) {
            const inputs = form.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=checkbox]):not([type=radio])');
            if (inputs.length >= 3 && /message|comment|inquir|enquir|question|subject/i.test(form.innerHTML)) return true;
          }
        }
        return false;
      }, PROVIDERS.source);
      const reqPath = new URL(url).pathname.replace(/\/$/, '');
      const finPath = new URL(final).pathname.replace(/\/$/, '');
      const blocked = /just a moment|verify you are human|attention required|access denied|checking your browser/i.test(text) && text.length < 1500;
      if (found && root(final) === root(url)) out[url] = ['working', final];
      else if (blocked) out[url] = ['bot_blocked', final];
      else if (root(final) !== root(url)) out[url] = ['wrong_page', final];
      else if (reqPath && !finPath) out[url] = ['wrong_page', final];
      else out[url] = ['no_form', final];
    } catch (e) {
      out[url] = [/ERR_NAME_NOT_RESOLVED|ERR_CONNECTION_REFUSED/.test(String(e)) ? 'dead' : 'bot_blocked', url];
    } finally {
      await page.close();
    }
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
