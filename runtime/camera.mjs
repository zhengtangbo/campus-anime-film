// The same eased travel drives both cameras across an edit. Offsetting the
// incoming path by a constant puts its settled framing back on the planned view.
export const cameraDirections = ['left', 'right', 'up', 'down', 'push', 'pull'];

const directionVectors = {
  left: [1, 0, 0], right: [-1, 0, 0], up: [0, 1, 0], down: [0, -1, 0],
  push: [0, 0, 1], pull: [0, 0, -1],
};

function travel(frame, frames) {
  const time = frame / frames;
  if (time <= -1) return 0;
  if (time < 0) return (time + 1) ** 2 / 4;
  if (time <= 1) return 0.25 + time / 2;
  if (time < 2) return 1 - (2 - time) ** 2 / 4;
  return 1;
}

function handoff(spec, frames) {
  if (spec?.type !== 'camera') return null;
  return {frames, vector: directionVectors[spec.direction].map((value) => value * (spec.amount ?? 12))};
}

export function sampleCameraTrack(track, frame) {
  const {inbound, outbound, duration} = track;
  const pose = [0, 0, 0];
  if (inbound) {
    const distance = travel(frame, inbound.frames) - 1;
    for (let i = 0; i < 3; i++) pose[i] += inbound.vector[i] * distance;
  }
  if (outbound) {
    const distance = travel(frame - duration, outbound.frames);
    for (let i = 0; i < 3; i++) pose[i] += outbound.vector[i] * distance;
  }
  return pose;
}

export function buildCameraTrack(duration, incomingSpec, inFrames, outgoingSpec, outFrames) {
  const inbound = handoff(incomingSpec, inFrames);
  const outbound = handoff(outgoingSpec, outFrames);
  if (!inbound && !outbound) return null;
  const track = {duration, inbound, outbound, overscan: 1};
  // Only the approach, overlap and settle can use extra space. Avoid scanning
  // the entire shot when its central section is stationary on this camera track.
  const inEnd = Math.min(duration, 2 * (inbound?.frames ?? 0) + 1);
  const outStart = Math.max(inEnd, duration - (outbound?.frames ?? 0));
  const outEnd = duration + (outbound?.frames ?? 0);
  const reserve = (frame) => {
    const [x, y, zoom] = sampleCameraTrack(track, frame);
    track.overscan = Math.max(track.overscan, 1 + (2 * Math.max(Math.abs(x), Math.abs(y)) - zoom) / 100);
  };
  for (let frame = 0; frame < inEnd; frame++) reserve(frame);
  for (let frame = outStart; frame < outEnd; frame++) reserve(frame);
  return track;
}
