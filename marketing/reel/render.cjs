// Renders reel.html frame by frame and pipes PNGs into ffmpeg.
// Usage: node render.js out.mp4 [fps]      |  node render.js --stills dir t1 t2 ...
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  await page.goto('file://' + path.resolve(__dirname, 'reel.html') + '?capture');
  await page.evaluate(() => document.fonts.ready);
  if (process.argv[2] === '--stills') {
    const dir = process.argv[3];
    for (const t of process.argv.slice(4)) {
      await page.evaluate(t => render(t), Number(t));
      await page.screenshot({ path: `${dir}/t${t}.png` });
    }
  } else {
    const out = process.argv[2], fps = Number(process.argv[3] || 30);
    const dur = await page.evaluate(() => DUR);
    const ff = spawn('ffmpeg', ['-y', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '17', '-preset', 'medium', '-movflags', '+faststart', out],
      { stdio: ['pipe', 'inherit', 'inherit'] });
    const n = Math.round(dur * fps);
    for (let i = 0; i < n; i++) {
      await page.evaluate(t => render(t), i / fps);
      const buf = await page.screenshot({ type: 'png' });
      if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    }
    ff.stdin.end();
    await new Promise(r => ff.on('close', r));
  }
  await browser.close();
})();
