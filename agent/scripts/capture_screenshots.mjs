import { spawn } from 'child_process';
import fs from 'fs';
import path from 'path';

const CHROME_PATH = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const DEBUG_PORT = 9222;
const USER_DATA_DIR = '/tmp/chrome_ss_profile_' + Date.now();

async function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function main() {
  console.log('[1] Spawning Chrome headless...');
  const chromeProc = spawn(CHROME_PATH, [
    '--headless=new',
    `--remote-debugging-port=${DEBUG_PORT}`,
    `--user-data-dir=${USER_DATA_DIR}`,
    '--no-first-run',
    '--no-default-browser-check',
    'about:blank',
  ]);

  chromeProc.on('error', (err) => console.error('Chrome spawn error:', err));

  // Wait for Chrome remote debugging port to be ready
  let versionData = null;
  for (let i = 0; i < 20; i++) {
    await sleep(300);
    try {
      const res = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json/list`);
      if (res.ok) {
        versionData = await res.json();
        break;
      }
    } catch {}
  }

  if (!versionData || versionData.length === 0) {
    console.error('Failed to connect to Chrome remote debugging port');
    chromeProc.kill();
    process.exit(1);
  }

  const page = versionData.find((p) => p.type === 'page') || versionData[0];
  console.log('[2] Found page target:', page.id, page.webSocketDebuggerUrl);

  const ws = new WebSocket(page.webSocketDebuggerUrl);

  let msgId = 1;
  const pending = new Map();

  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.id && pending.has(data.id)) {
      const { resolve, reject } = pending.get(data.id);
      pending.delete(data.id);
      if (data.error) reject(data.error);
      else resolve(data.result);
    }
  };

  await new Promise((resolve) => ws.onopen = resolve);

  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = msgId++;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }

  console.log('[3] Enabling CDP domains...');
  await send('Page.enable');
  await send('Runtime.enable');
  await send('DOM.enable');

  console.log('[4] Navigating to http://localhost:3000/#api-key ...');
  await send('Page.navigate', { url: 'http://localhost:3000/#api-key' });
  await sleep(1500);

  console.log('[5] Setting authentication session in localStorage...');
  const initScript = `
    const user = {
      id: "usr_test_iso_a",
      name: "Suresh Reddy (Admin)",
      email: "iso_a@test.local",
      role: "ADMIN",
      organization_id: "org_test_iso_a",
      organization_name: "వెన్నెల హైట్స్ (Vennela Heights)",
      must_change_password: false
    };
    localStorage.setItem('client_access_token', 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c3JfdGVzdF9pc29fYSIsImVtYWlsIjoiaXNvX2FAdGVzdC5sb2NhbCIsIm9yZ2FuaXphdGlvbl9pZCI6Im9yZ190ZXN0X2lzb19hIiwicm9sZSI6IkFETUlOIiwibXVzdF9jaGFuZ2VfcGFzc3dvcmQiOmZhbHNlLCJleHAiOjE3OTM0NDQ4ODcsImlhdCI6MTc5Mjg0MDA4NywidHlwZSI6ImFjY2VzcyJ9.2ThpiyRGE5FnGey-4FQ4XgdGjJoaGDDNq2UXqv44iRo');
    localStorage.setItem('client_auth_user', JSON.stringify(user));
    localStorage.setItem('client_current_page', 'api-key');
    window.location.hash = '#api-key';
  `;
  await send('Runtime.evaluate', { expression: initScript });

  console.log('[6] Reloading page to load ApiKeyPage...');
  await send('Page.reload');
  await sleep(2500);

  const outDir = path.resolve('docs/crm/screenshots');
  if (!fs.existsSync(outDir)) {
    fs.mkdirSync(outDir, { recursive: true });
  }

  const viewports = [
    { width: 360, height: 800, suffix: '360px.png', mobile: true },
    { width: 768, height: 1024, suffix: '768px.png', mobile: false },
    { width: 1280, height: 900, suffix: '1280px.png', mobile: false },
  ];

  // Capture ApiKeyPage screenshots
  for (const vp of viewports) {
    const filename = `website-intake-${vp.suffix}`;
    console.log(`[7] Capturing Website Intake at ${vp.width}x${vp.height}...`);
    await send('Emulation.setDeviceMetricsOverride', {
      width: vp.width,
      height: vp.height,
      deviceScaleFactor: 2,
      mobile: vp.mobile,
    });
    await sleep(600);

    const shot = await send('Page.captureScreenshot', {
      format: 'png',
      captureBeyondViewport: false,
    });

    const filePath = path.join(outDir, filename);
    fs.writeFileSync(filePath, Buffer.from(shot.data, 'base64'));
    console.log(`[✓] Saved: ${filePath} (${fs.statSync(filePath).size} bytes)`);
  }

  // Navigate to LeadsPage
  console.log('[8] Navigating to Leads page (#leads)...');
  await send('Runtime.evaluate', {
    expression: `
      localStorage.setItem('client_current_page', 'leads');
      window.location.hash = '#leads';
    `,
  });
  await send('Page.reload');
  await sleep(2500);

  // Capture LeadsPage screenshots
  for (const vp of viewports) {
    const filename = `leads-consent-${vp.suffix}`;
    console.log(`[9] Capturing Leads page at ${vp.width}x${vp.height}...`);
    await send('Emulation.setDeviceMetricsOverride', {
      width: vp.width,
      height: vp.height,
      deviceScaleFactor: 2,
      mobile: vp.mobile,
    });
    await sleep(600);

    const shot = await send('Page.captureScreenshot', {
      format: 'png',
      captureBeyondViewport: false,
    });

    const filePath = path.join(outDir, filename);
    fs.writeFileSync(filePath, Buffer.from(shot.data, 'base64'));
    console.log(`[✓] Saved: ${filePath} (${fs.statSync(filePath).size} bytes)`);
  }

  ws.close();
  chromeProc.kill();
  console.log('[✓] All screenshots captured successfully.');
}

main().catch((err) => {
  console.error('Fatal error capturing screenshots:', err);
  process.exit(1);
});
