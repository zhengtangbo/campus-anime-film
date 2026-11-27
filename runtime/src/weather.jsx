import React from 'react';
import {AbsoluteFill, random, useCurrentFrame, useVideoConfig} from 'remotion';

const noise = encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144">
<filter id="g"><feTurbulence type="fractalNoise" baseFrequency="0.69" numOctaves="2" seed="23"/><feColorMatrix type="saturate" values="0"/></filter>
<rect width="144" height="144" filter="url(#g)"/></svg>`);

const bands = {
  mist: {
    width: 78, height: 16, opacity: 0.12, drift: 3,
    background: 'radial-gradient(ellipse at 29% 50%, #dce9ee 0%, transparent 67%), radial-gradient(ellipse at 70% 48%, #d9e5e5 0%, transparent 70%)',
    mixBlendMode: 'screen',
  },
  cloud: {
    width: 76, height: 36, opacity: 0.07, drift: 2,
    background: 'radial-gradient(ellipse at 42% 50%, #54738b, #6c8497 26%, transparent 70%)',
    mixBlendMode: 'multiply',
  },
  glint: {
    width: 28, height: 7, opacity: 0.13, drift: 2,
    background: 'radial-gradient(ellipse, #fff5db 0%, #ffce78 15%, #f7ac59 28%, transparent 68%)',
    mixBlendMode: 'screen',
  },
};

export function Weather({weather, shotId, frameOverride}) {
  const localFrame = useCurrentFrame();
  const frame = frameOverride ?? localFrame;
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const noiseFrame = Math.floor(frame / Math.max(1, Math.round(fps / 30)));
  return (
    <AbsoluteFill style={{pointerEvents: 'none', overflow: 'hidden'}}>
      {Object.entries(bands).map(([name, defaults]) => {
        if (!weather[name]) return null;
        const {x = 50, y = 50, width, height, opacity, drift, background, mixBlendMode} = {...defaults, ...weather[name]};
        const phase = random(`${shotId}/weather/${name}`) * Math.PI * 2;
        const horizontal = x + t * drift + Math.sin(t * 1.4 + phase) * (name === 'glint' ? 1.35 : 0.6);
        const variation = name === 'glint' ? 0.81 + 0.19 * Math.sin(t * 3.2 + phase) : 0.94 + 0.06 * Math.sin(t + phase);
        return (
          <div key={name} style={{
            position: 'absolute', left: `${horizontal}%`, top: `${y}%`, width: `${width}%`, height: `${height}%`,
            translate: '-50% -50%', background, mixBlendMode, opacity: opacity * variation,
          }} />
        );
      })}
      {weather.grain ? <AbsoluteFill style={{
        opacity: weather.grain, mixBlendMode: 'soft-light', backgroundImage: `url("data:image/svg+xml,${noise}")`,
        backgroundSize: '144px 144px',
        backgroundPosition: `${144 * random(`${shotId}/grain/${noiseFrame}/x`)}px ${144 * random(`${shotId}/grain/${noiseFrame}/y`)}px`,
      }} /> : null}
    </AbsoluteFill>
  );
}
