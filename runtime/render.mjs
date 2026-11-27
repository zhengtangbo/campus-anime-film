import {mkdir, mkdtemp, readFile, realpath, rm, stat} from 'node:fs/promises';
import {availableParallelism} from 'node:os';
import {dirname, isAbsolute, join, relative, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';
import {bundle} from '@remotion/bundler';
import {openBrowser, renderMedia, renderStill, selectComposition} from '@remotion/renderer';
import {buildTimeline, validateManifest} from './manifest.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const usage = `node render.mjs --project film.json --assets assets --out picture.mp4
node render.mjs --project film.json --assets assets --out stills --frames 0,120,240

--shot ID           Render one shot with its incoming transition.
--range START:END   Render the inclusive frame range.
--scale 0.5         Render a draft at half the configured resolution.
--browser PATH      Use a local Chrome or Edge executable.
--concurrency 4     Set the browser worker count.
--check             Validate JSON, assets and timeline without starting Chrome.`;

const strings = ['project', 'assets', 'out', 'frames', 'shot', 'range', 'scale', 'browser', 'concurrency'];
const options = Object.fromEntries(strings.map((key) => [key, {type: 'string'}]));
options.help = {type: 'boolean'};
options.check = {type: 'boolean'};

function isInside(parent, path) {
  const location = relative(parent, path);
  return location !== '..' && !location.startsWith('../') && !location.startsWith('..\\') && !isAbsolute(location);
}

async function browserPath(explicit) {
  const requested = explicit ?? process.env.CAMPUS_CHROME;
  if (requested) {
    if (!(await stat(requested).catch(() => null))?.isFile()) throw new Error(`Browser not found: ${requested}`);
    return resolve(requested);
  }
  const roots = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA];
  for (const root of roots.filter(Boolean)) {
    for (const executable of ['Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe']) {
      const candidate = join(root, executable);
      if ((await stat(candidate).catch(() => null))?.isFile()) return candidate;
    }
  }
  return undefined;
}

async function main() {
  const {values: args} = parseArgs({options});
  if (args.help) {
    console.log(usage);
    return;
  }
  if (!args.project) throw new Error(usage);
  if (!args.check && !args.out) throw new Error('An explicit --out is required for rendering.');
  const project = resolve(args.project);
  const assets = await realpath(resolve(args.assets ?? join(dirname(project), 'assets')));
  const film = JSON.parse((await readFile(project, 'utf8')).replace(/^\uFEFF/u, ''));
  const files = validateManifest(film);
  for (const path of files) {
    const full = await realpath(join(assets, path)).catch(() => null);
    if (!full || !isInside(assets, full) || !(await stat(full)).isFile()) {
      throw new Error(`Asset missing or outside asset folder: ${path}`);
    }
  }

  const timeline = buildTimeline(film.shots);
  console.log(JSON.stringify(film.shots.map((shot, index) => ({
    id: shot.id,
    from: timeline[index].start,
    through: timeline[index].end - 1,
    transitionFrames: timeline[index].blendFrames,
  }))));
  console.log(`${film.width}×${film.height} @ ${film.fps} fps · ${film.totalFrames} frames`);
  if (args.check) return;

  if ([args.shot, args.range, args.frames].filter(Boolean).length > 1) {
    throw new Error('Choose only one of --shot, --range and --frames.');
  }
  const frames = args.frames?.split(',').map((value) => {
    const input = value.trim();
    const frame = Number(input);
    if (!/^\d+$/u.test(input) || !Number.isInteger(frame) || frame >= film.totalFrames) {
      throw new Error(`Frame is outside the timeline: ${value}`);
    }
    return frame;
  });
  let frameRange;
  if (args.range) {
    if (!/^\d+:\d+$/u.test(args.range)) throw new Error('--range must be START:END.');
    const [from, to] = args.range.split(':').map(Number);
    if (from > to || to >= film.totalFrames) throw new Error('--range is outside the timeline.');
    frameRange = [from, to];
  }
  if (args.shot) {
    const index = film.shots.findIndex((shot) => shot.id === args.shot);
    if (index === -1) throw new Error(`Unknown shot: ${args.shot}`);
    frameRange = [timeline[index].start, timeline[index].end - 1];
  }

  const scale = Number(args.scale ?? 1);
  if (!Number.isFinite(scale) || scale < 0.1 || scale > 1 ||
      ![film.width, film.height].every((extent) => (extent * scale) % 2 === 0)) {
    throw new Error('--scale must produce even pixel dimensions and be between 0.1 and 1.');
  }
  const concurrency = Number(args.concurrency ?? Math.min(6, availableParallelism()));
  if (!Number.isInteger(concurrency) || concurrency < 1 || concurrency > 16) {
    throw new Error('--concurrency must be an integer between 1 and 16.');
  }

  const out = resolve(args.out);
  if (isInside(assets, out)) throw new Error('Save renders outside the asset folder.');
  const outputParent = dirname(out);
  if (outputParent.includes('!')) throw new Error('The render output directory cannot contain !.');
  await mkdir(outputParent, {recursive: true});
  const temp = await mkdtemp(join(outputParent, '.campus-remotion-'));
  let browser;
  try {
    const serveUrl = await bundle({
      entryPoint: join(here, 'src', 'index.jsx'),
      outDir: join(temp, 'bundle'),
      publicDir: assets,
      enableCaching: true,
    });
    const browserExecutable = await browserPath(args.browser);
    browser = await openBrowser('chrome', {browserExecutable, logLevel: 'warn'});
    const inputProps = {film};
    const composition = await selectComposition({serveUrl, puppeteerInstance: browser, id: 'CampusFilm', inputProps});
    if (frames) {
      await mkdir(out, {recursive: true});
      for (const frame of new Set(frames)) {
        const output = join(out, `frame-${String(frame).padStart(5, '0')}.jpg`);
        await renderStill({
          serveUrl, puppeteerInstance: browser, composition, inputProps, frame, scale,
          output, imageFormat: 'jpeg', jpegQuality: 95, overwrite: true, logLevel: 'warn',
        });
        console.log(output);
      }
      return;
    }
    let reported = -1;
    await renderMedia({
      serveUrl, puppeteerInstance: browser, composition, inputProps, frameRange, scale,
      codec: 'h264', muted: true, outputLocation: out, crf: 17, imageFormat: 'jpeg',
      jpegQuality: 95, colorSpace: 'bt709', pixelFormat: 'yuv420p', x264Preset: 'fast',
      concurrency, timeoutInMilliseconds: 90000, overwrite: true, logLevel: 'warn',
      onProgress: ({progress, renderedFrames}) => {
        const next = Math.floor(progress * 10);
        if (next > reported) {
          reported = next;
          console.log(`Render ${Math.round(100 * progress)}% (${renderedFrames} frames)`);
        }
      },
    });
    console.log(out);
  } finally {
    await browser?.close({silent: true});
    await rm(temp, {recursive: true, force: true, maxRetries: 6});
  }
}

main().catch((error) => {
  console.error(error.stack ?? error.message);
  process.exitCode = 1;
});
