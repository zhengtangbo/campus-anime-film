import {buildCameraTrack, cameraDirections} from './camera.mjs';

export const motionPresets = {
  push: {from: [1.012, 0, 0], to: [1.10, 0, 0]},
  pull: {from: [1.12, 0, 0.4], to: [1.015, 0, 0]},
  left: {from: [1.08, 2.1, 0], to: [1.08, -2.1, 0]},
  right: {from: [1.08, -2.1, 0], to: [1.08, 2.1, 0]},
  rise: {from: [1.08, 0, -2.1], to: [1.08, 0, 2.1]},
  down: {from: [1.08, 0, 2.1], to: [1.08, 0, -2.1]},
  hold: {from: [1, 0, 0], to: [1, 0, 0]},
};

export const transitionLengths = {
  cut: 0,
  match: 0,
  dissolve: 10,
  sky: 12,
  foreground: 9,
  flash: 6,
  camera: 16,
};

const motionEases = ['linear', 'gentle', 'ease-in', 'ease-out'];

export function buildTimeline(shots) {
  let start = 0;
  const timeline = shots.map((shot) => {
    const transition = shot.transition ?? {type: 'cut'};
    const blendFrames = start === 0 ? 0 : transition.frames ?? transitionLengths[transition.type];
    const result = {start, end: start + shot.frames, blendFrames};
    start = result.end;
    return result;
  });
  return timeline.map((entry, index) => ({
    ...entry,
    camera: buildCameraTrack(shots[index].frames, index ? shots[index].transition : null, entry.blendFrames,
      shots[index + 1]?.transition, timeline[index + 1]?.blendFrames ?? 0),
  }));
}

const int = (value, min, max = Number.MAX_SAFE_INTEGER) =>
  Number.isInteger(value) && value >= min && value <= max;
const number = (value, min, max) =>
  typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
const object = (value) => value && typeof value === 'object' && !Array.isArray(value);
const oneOf = (value, options) => options.includes(value);
const text = (value) => typeof value === 'string' && value.trim().length > 0;
const rgbHex = (value) => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value);

export function safeAsset(value) {
  return text(value) && !/[\u0000-\u001f%?#:\\]/u.test(value) &&
    value.split('/').every((part) => part && part !== '.' && part !== '..');
}

function checkMotion(value) {
  const point = (pair) => Array.isArray(pair) && pair.length === 3 &&
    number(pair[0], 1, 3) && number(pair[1], -100, 100) && number(pair[2], -100, 100);
  return value === undefined || Object.hasOwn(motionPresets, value) ||
    (object(value) && point(value.from) && point(value.to) &&
      (value.ease === undefined || oneOf(value.ease, motionEases)));
}

export function validateManifest(film) {
  if (!object(film)) throw new Error('Manifest must be a JSON object.');
  if (!int(film.width, 16, 3840) || film.width % 2 ||
      !int(film.height, 16, 3840) || film.height % 2) {
    throw new Error('Width and height must be even pixel dimensions up to 3840.');
  }
  if (!int(film.fps, 1, 120)) throw new Error('fps must be an integer between 1 and 120.');
  if (!Array.isArray(film.shots) || !film.shots.length) throw new Error('Provide at least one shot.');

  const ids = new Set();
  const assets = new Set();
  function checkAsset(path, label) {
    if (!safeAsset(path)) throw new Error(`${label} must be an assets-relative path using forward slashes.`);
    assets.add(path);
  }
  let total = 0;
  for (const [index, shot] of film.shots.entries()) {
    const label = `shots[${index}]`;
    const check = (condition, message) => {
      if (!condition) throw new Error(`${label} ${message}`);
    };
    check(object(shot) && typeof shot.id === 'string' && /^[a-z0-9_-]+$/i.test(shot.id) && !ids.has(shot.id), 'needs a unique alphanumeric id.');
    ids.add(shot.id);
    check(int(shot.frames, 1), 'frames must be a positive integer.');
    total += shot.frames;
    checkAsset(shot.src, `${label}.src`);
    check(shot.media === undefined || oneOf(shot.media, ['image', 'video']), 'media must be image or video.');
    check(shot.sourceStart === undefined || int(shot.sourceStart, 0), 'sourceStart must be a nonnegative frame number.');
    check(checkMotion(shot.motion), 'motion must name a preset or specify from and to as [scale,xPct,yPct].');
    check(shot.crop === undefined || (Array.isArray(shot.crop) && shot.crop.length === 2 && shot.crop.every((x) => number(x, 0, 100))), 'crop must be [xPct,yPct].');

    if (shot.transition !== undefined) {
      const t = shot.transition;
      check(object(t) && Object.hasOwn(transitionLengths, t.type), 'transition type is unknown.');
      const frames = t.frames ?? transitionLengths[t.type];
      check(int(frames, 0, shot.frames - 1), 'transition frames must fit within this shot.');
      if (t.type === 'camera') {
        check(index > 0 && frames >= 2 && frames <= film.shots[index - 1].frames,
          'camera transition requires a preceding shot and at least two frames that fit both shots.');
        check(oneOf(t.direction, cameraDirections), 'camera transition direction must be left, right, up, down, push or pull.');
        check(t.amount === undefined || number(t.amount, 1, 28), 'camera transition amount must be from 1 to 28 percent.');
        check(t.blend === undefined || oneOf(t.blend, ['dissolve', 'wipe']), 'camera transition blend must be dissolve or wipe.');
        check(t.softness === undefined || number(t.softness, 3, 30), 'camera wipe softness must be from 3 to 30 percent.');
        check(t.postroll === undefined || typeof t.postroll === 'boolean', 'camera transition postroll must be a boolean.');
      } else {
        check(t.direction === undefined || oneOf(t.direction, ['left', 'right']), 'transition direction must be left or right.');
      }
      check(t.color === undefined || rgbHex(t.color), 'transition color must use #RRGGBB.');
    }

    if (shot.title !== undefined) {
      const t = shot.title;
      check(object(t) && text(t.text), 'title needs nonempty text.');
      check(t.sub === undefined || typeof t.sub === 'string', 'title sub needs a string.');
      const from = t.from ?? 0;
      check(int(from, 0, shot.frames - 1) && int(t.frames ?? shot.frames - from, 1, shot.frames - from), 'title range must fit within this shot.');
      check(t.position === undefined || oneOf(t.position, ['center', 'lower-left', 'lower-center']), 'title position is unknown.');
      check(t.style === undefined || oneOf(t.style, ['opening', 'closing', 'location']), 'title style is unknown.');
    }

    if (shot.layers !== undefined) {
      check(Array.isArray(shot.layers), 'layers must be an array.');
      for (const [layerIndex, layer] of shot.layers.entries()) {
        check(object(layer), `layers[${layerIndex}] needs an object.`);
        checkAsset(layer.src, `${label}.layers[${layerIndex}].src`);
        check(checkMotion(layer.motion), `layers[${layerIndex}] motion is invalid.`);
        check(layer.opacity === undefined || number(layer.opacity, 0, 1), `layers[${layerIndex}] opacity is invalid.`);
        check(layer.depth === undefined || number(layer.depth, -1, 1), `layers[${layerIndex}] depth must be between -1 and 1.`);
      }
    }

    if (shot.actors !== undefined) {
      check(Array.isArray(shot.actors), 'actors must be an array.');
      const position = (value) => Array.isArray(value) && value.length === 2 &&
        value.every((coord) => number(coord, 0, 100));
      for (const [actorIndex, actor] of shot.actors.entries()) {
        const prefix = `actors[${actorIndex}]`;
        check(object(actor), `${prefix} needs an object.`);
        const hasSprites = Array.isArray(actor.frames) && actor.frames.length > 0;
        const hasVideo = object(actor.video);
        check((hasSprites && actor.video === undefined) || (hasVideo && actor.frames === undefined),
          `${prefix} needs one ordered image sequence or one video.`);
        if (hasSprites) {
          for (const file of actor.frames) checkAsset(file, `${label}.${prefix}.frames`);
          check(int(actor.stepFrames, 1), `${prefix}.stepFrames must be a positive integer.`);
        } else {
          checkAsset(actor.video.src, `${label}.${prefix}.video.src`);
          check(int(actor.video.frames, 1), `${prefix}.video.frames must be a positive integer.`);
          check(actor.video.sourceStart === undefined || int(actor.video.sourceStart, 0), `${prefix}.video.sourceStart must be nonnegative.`);
          check(actor.video.loop === undefined || typeof actor.video.loop === 'boolean', `${prefix}.video.loop must be a boolean.`);
        }
        check(actor.anchor === undefined || position(actor.anchor), `${prefix}.anchor must be [xPct,yPct].`);
        check(actor.poseAnchors === undefined || (hasSprites && Array.isArray(actor.poseAnchors) &&
          actor.poseAnchors.length === actor.frames.length && actor.poseAnchors.every(position)), `${prefix}.poseAnchors must have one [xPct,yPct] per sprite.`);
        check(actor.loop === undefined || typeof actor.loop === 'boolean', `${prefix}.loop must be a boolean.`);
        check(actor.space === undefined || oneOf(actor.space, ['screen', 'plate']), `${prefix}.space must be screen or plate.`);
        check(position(actor.positionFrom) && position(actor.positionTo), `${prefix} positions must use [xPct,yPct].`);
        check(number(actor.heightFrom, 1, 100) && number(actor.heightTo, 1, 100), `${prefix} heights must be percentages of frame height.`);
        check(actor.delay === undefined || int(actor.delay, 0, shot.frames - 1), `${prefix}.delay must fit within the shot.`);
        check(actor.shadow === undefined || typeof actor.shadow === 'boolean', `${prefix}.shadow must be a boolean.`);
        check(actor.opacity === undefined || number(actor.opacity, 0, 1), `${prefix}.opacity must be between 0 and 1.`);
      }
    }

    if (shot.environment !== undefined) {
      const e = shot.environment;
      check(object(e) && oneOf(e.type, ['petals', 'dust', 'light', 'snow']), 'environment type is unknown.');
      check(e.amount === undefined || int(e.amount, 0, 40), 'environment amount must be an integer from 0 through 40.');
      check(e.seed === undefined || typeof e.seed === 'string' || int(e.seed, 0), 'environment seed must be a string or nonnegative integer.');
      check(e.x === undefined || number(e.x, 0, 100), 'environment x must be a percentage.');
      check(e.y === undefined || number(e.y, 0, 100), 'environment y must be a percentage.');
    }

    if (shot.weather !== undefined) {
      const weather = shot.weather;
      check(object(weather), 'weather must be an object.');
      check(weather.grain === undefined || number(weather.grain, 0, 0.12), 'weather.grain must be from 0 to 0.12.');
      for (const name of ['mist', 'cloud', 'glint']) {
        const band = weather[name];
        if (band === undefined) continue;
        check(object(band), `weather.${name} must be an object.`);
        for (const key of ['x', 'y', 'width', 'height']) {
          check(band[key] === undefined || number(band[key], (key === 'width' || key === 'height') ? 1 : 0, 100),
            `weather.${name}.${key} must be a percentage.`);
        }
        check(band.opacity === undefined || number(band.opacity, 0, 0.25), `weather.${name}.opacity must be from 0 to 0.25.`);
        check(band.drift === undefined || number(band.drift, -20, 20), `weather.${name}.drift must be from -20 to 20 percent per second.`);
      }
    }
  }
  if (film.totalFrames !== total) {
    throw new Error(`Manifest totalFrames is ${film.totalFrames}, while its shots add up to ${total}.`);
  }
  return [...assets];
}
