import React, {useMemo} from 'react';
import {
  AbsoluteFill, Composition, Easing, Freeze, Img, Loop, OffthreadVideo, Sequence,
  interpolate, random, registerRoot, staticFile, useCurrentFrame, useVideoConfig,
} from 'remotion';
import {buildTimeline, motionPresets} from '../manifest.mjs';
import {sampleCameraTrack} from '../camera.mjs';
import {Weather} from './weather.jsx';

const clampSettings = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'};
const motionEasings = {
  linear: Easing.linear,
  gentle: Easing.bezier(0.35, 0.15, 0.55, 0.95),
  'ease-in': Easing.in(Easing.quad),
  'ease-out': Easing.out(Easing.quad),
};
const curve = Easing.bezier(0.36, 0, 0.47, 1);

function cameraStyle(motion, frame, duration, width, height) {
  const settings = typeof motion === 'string' ? motionPresets[motion] : motion;
  const {from, to, ease = 'linear'} = settings ?? motionPresets.hold;
  const travel = (a, b) => interpolate(frame, [0, Math.max(1, duration - 1)], [a, b], {
    ...clampSettings,
    easing: motionEasings[ease],
  });
  const scale = travel(from[0], to[0]);
  const offset = (index, extent) => {
    const edge = (scale - 1) * extent / 2;
    const px = travel(from[index], to[index]) * extent / 100;
    return Math.min(edge, Math.max(-edge, px));
  };
  return {scale, translate: `${offset(1, width)}px ${offset(2, height)}px`};
}

function Plate({plate, duration, crop = [50, 50], camera}) {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const style = {
    width: '100%',
    height: '100%',
    objectFit: 'cover',
    objectPosition: `${crop[0]}% ${crop[1]}%`,
    ...cameraStyle(plate.motion, frame, duration, width, height),
    opacity: plate.opacity ?? 1,
  };
  const src = staticFile(plate.src);
  // Depth only applies to authored transparent scene planes. A facade and its
  // lettering keep depth at zero so the outer camera moves them together.
  const depth = (plate.depth ?? 0) * 0.22;
  const parallax = camera && depth ? {
    translate: `${width * camera[0] * depth / 100}px ${height * camera[1] * depth / 100}px`,
    scale: 1 + camera[2] * depth / 100,
  } : undefined;
  return (
    <AbsoluteFill style={parallax}>
      {(plate.media ?? (/\.(mp4|webm|mov|m4v)$/iu.test(plate.src) ? 'video' : 'image')) === 'video' ? (
        <OffthreadVideo src={src} trimBefore={plate.sourceStart ?? 0} muted style={style} />
      ) : (
        <Img src={src} style={style} />
      )}
    </AbsoluteFill>
  );
}

function ActorVideo({video, style}) {
  const picture = <OffthreadVideo src={staticFile(video.src)} trimBefore={video.sourceStart ?? 0}
    transparent muted style={style} />;
  if (video.loop !== false) return <Loop durationInFrames={video.frames}>{picture}</Loop>;
  return <Freeze frame={video.frames - 1} active={(frame) => frame >= video.frames}>{picture}</Freeze>;
}

function WalkingActor({actor, duration, motion}) {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const elapsed = frame - (actor.delay ?? 0);
  if (elapsed < 0) return null;
  const progress = Math.min(1, elapsed / Math.max(1, duration - (actor.delay ?? 0) - 1));
  const lerp = (from, to) => from + (to - from) * progress;
  const [x, y] = actor.positionFrom.map((value, index) => lerp(value, actor.positionTo[index]));
  const size = height * lerp(actor.heightFrom, actor.heightTo) / 100;
  const sourceFrame = actor.frames ? Math.floor(elapsed / actor.stepFrames) : 0;
  const pose = actor.frames ? (actor.loop === false ? Math.min(actor.frames.length - 1, sourceFrame) :
    sourceFrame % actor.frames.length) : 0;
  const [anchorX, anchorY] = actor.poseAnchors?.[pose] ?? actor.anchor ?? [50, 100];
  const imageStyle = {
    position: 'absolute', left: 0, top: 0, height: size, width: 'auto',
    maxWidth: 'none', translate: `${-anchorX}% ${-anchorY}%`,
  };
  const actorCamera = actor.space === 'plate' ? cameraStyle(motion, frame, duration, width, height) : {};
  return (
    <AbsoluteFill style={{...actorCamera, pointerEvents: 'none', opacity: actor.opacity ?? 1}}>
      <div style={{position: 'absolute', left: `${x}%`, top: `${y}%`, width: 0, height: 0}}>
        {actor.shadow ? <div style={{
          position: 'absolute', left: 0, top: 0, width: size * 0.32, height: size * 0.069,
          translate: '-48% -30%', rotate: '-12deg',
          background: 'radial-gradient(ellipse, rgba(30,44,62,0.35), transparent 70%)',
        }} /> : null}
        {actor.video ? (
          <Sequence from={actor.delay ?? 0} layout="none">
            <ActorVideo video={actor.video} style={imageStyle} />
          </Sequence>
        ) : <Img src={staticFile(actor.frames[pose])} style={imageStyle} />}
      </div>
    </AbsoluteFill>
  );
}

function Ambient({environment, shotId}) {
  const frame = useCurrentFrame();
  const {height, fps} = useVideoConfig();
  const sec = frame / fps;
  const x = environment.x ?? 18;
  const y = environment.y ?? 22;
  if (environment.type === 'light') {
    const strength = (environment.amount ?? 14) / 40;
    return <AbsoluteFill style={{
      background: `radial-gradient(ellipse at ${x}% ${y}%, rgba(255,238,201,0.38), rgba(255,224,170,0.14) 22%, transparent 53%)`,
      mixBlendMode: 'screen',
      opacity: strength * (0.90 + 0.10 * Math.sin(sec * 1.4)),
    }} />;
  }
  const seed = environment.seed ?? shotId;
  const petals = environment.type === 'petals';
  const snow = environment.type === 'snow';
  return <AbsoluteFill style={{overflow: 'hidden'}}>
    {Array.from({length: environment.amount ?? (petals ? 7 : snow ? 18 : 14)}, (_, index) => {
      const rand = (tag) => random(`${seed}/${index}/${tag}`);
      const depth = rand('depth');
      const radius = (petals ? 4 + depth * 9 : 1.2 + depth * (snow ? 5.2 : 3)) * height / 720;
      const sway = snow ? Math.sin(sec * (0.6 + depth) + rand('phase') * 6.3) * (0.4 + depth * 1.4) : 0;
      const x = (rand('x') * 108 + sway + sec * (1.5 + depth * 3.5) + 108) % 108 - 4;
      const speed = petals ? 7 + rand('fall') * 7 : snow ? 3 + depth * 8 : 1 + rand('rise') * 3;
      const y = (rand('y') * 108 + sec * speed) % 108 - 4;
      return <div key={index} style={{
        position: 'absolute',
        left: `${x}%`,
        top: `${y}%`,
        width: radius,
        height: petals ? radius * 0.6 : radius,
        borderRadius: petals ? '25% 70% 35% 70%' : '50%',
        backgroundColor: petals ? '#ffc1ca' : snow ? '#ffffff' : '#fff4d6',
        opacity: (0.28 + rand('alpha') * 0.42) * (0.83 + 0.17 * Math.sin(sec * 2.8 + rand('phase') * 6.3)),
        rotate: `${rand('tilt') * 360 + sec * 28}deg`,
        filter: `blur(${(snow ? depth * 1.9 : rand('blur')).toFixed(2)}px)`,
      }} />;
    })}
  </AbsoluteFill>;
}

function Title({title, duration}) {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const start = title.from ?? 0;
  const length = title.frames ?? duration - start;
  if (frame < start || frame >= start + length) return null;
  const local = frame - start;
  const edge = Math.max(1, Math.min(12, Math.floor(length / 4)));
  const entrance = Math.min(1, (local + 1) / edge);
  const exit = Math.min(1, (length - local) / edge);
  const alpha = curve(Math.min(entrance, exit));
  const position = title.position ?? (title.style === 'location' ? 'lower-left' : 'center');
  const center = position === 'center';
  const left = position === 'lower-left';
  const fontSize = height * (title.style === 'location' ? 0.050 : 0.093);
  const padding = width * 0.069;
  return (
    <AbsoluteFill style={{justifyContent: center ? 'center' : 'flex-end', alignItems: left ? 'flex-start' : 'center',
      padding: `0 ${padding}px ${center ? 0 : height * 0.108}px`}}>
      <div style={{
        textAlign: left ? 'left' : 'center',
        color: '#fffaf0',
        textShadow: '0 3px 16px rgba(19,39,51,.75), 0 1px 3px rgba(16,34,49,.8)',
        fontFamily: "'Songti SC','STSong','SimSun','Microsoft YaHei',serif",
        opacity: alpha,
        translate: `0 ${(1 - curve(entrance)) * height * 0.014}px`,
      }}>
        <div style={{fontSize, fontWeight: 700, letterSpacing: '0.15em', lineHeight: 1.13}}>{title.text}</div>
        {title.sub ? <div style={{
          fontFamily: "'Microsoft YaHei',sans-serif",
          fontSize: fontSize * 0.35,
          letterSpacing: '0.20em',
          marginTop: fontSize * 0.31,
        }}>{title.sub}</div> : null}
      </div>
    </AbsoluteFill>
  );
}

function Shot({shot, camera, weatherFrame}) {
  return (
    <AbsoluteFill style={{overflow: 'hidden', backgroundColor: '#091320'}}>
      <Plate plate={shot} duration={shot.frames} crop={shot.crop} />
      {shot.weather ? <Weather weather={shot.weather} shotId={shot.id} frameOverride={weatherFrame} /> : null}
      {shot.actors?.map((actor, index) => <WalkingActor key={index} actor={actor} duration={shot.frames} motion={shot.motion} />)}
      {shot.layers?.map((layer) => <Plate key={layer.src} plate={layer} duration={shot.frames} camera={camera} />)}
      {shot.environment ? <Ambient environment={shot.environment} shotId={shot.id} /> : null}
    </AbsoluteFill>
  );
}

function FramedShot({shot, track, cameraFrame, freezeContentAt}) {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const pose = track ? sampleCameraTrack(track, cameraFrame ?? frame) : undefined;
  const content = <Shot shot={shot} camera={pose} weatherFrame={cameraFrame} />;
  const picture = freezeContentAt === undefined ? content : <Freeze frame={freezeContentAt}>{content}</Freeze>;
  const label = shot.title && freezeContentAt === undefined ? <Title title={shot.title} duration={shot.frames} /> : null;
  if (!track) return <>{picture}{label}</>;
  const [x, y, zoom] = pose;
  return (
    <>
      <AbsoluteFill style={{
        scale: track.overscan + zoom / 100,
        translate: `${width * x / 100}px ${height * y / 100}px`,
      }}>
        {picture}
      </AbsoluteFill>
      {label}
    </>
  );
}

const revealEdges = {left: 'to right', right: 'to left', up: 'to bottom', down: 'to top'};

function movingBlend(transition, progress) {
  if (transition.blend !== 'wipe') return {opacity: progress};
  const soft = (transition.softness ?? 14) / 2;
  const cursor = progress * (100 + 2 * soft) - soft;
  const edge = revealEdges[transition.direction];
  let mask;
  if (edge) {
    mask = `linear-gradient(${edge}, #000 ${cursor - soft}%, transparent ${cursor + soft}%)`;
  } else if (transition.direction === 'push') {
    mask = `radial-gradient(ellipse farthest-corner, #000 ${cursor - soft}%, transparent ${cursor + soft}%)`;
  } else {
    mask = `radial-gradient(ellipse farthest-corner, transparent ${100 - cursor - soft}%, #000 ${100 - cursor + soft}%)`;
  }
  return {maskImage: mask, WebkitMaskImage: mask};
}

function IncomingShot({shot, previous, entry, previousEntry}) {
  const frame = useCurrentFrame();
  const {width} = useVideoConfig();
  const {blendFrames, camera} = entry;
  const transition = shot.transition;
  if (!previous || blendFrames === 0 || frame >= blendFrames ||
      transition?.type === 'cut' || transition?.type === 'match') {
    return <FramedShot shot={shot} track={camera} />;
  }
  const progress = blendFrames === 1 ? 1 : frame / (blendFrames - 1);
  const mix = curve(progress);
  if (transition.type === 'camera') {
    const carriedFrame = previous.frames + frame;
    return (
      <AbsoluteFill style={{overflow: 'hidden'}}>
        <FramedShot shot={previous} track={previousEntry.camera} cameraFrame={carriedFrame}
          freezeContentAt={transition.postroll ? carriedFrame : previous.frames - 1} />
        <AbsoluteFill style={movingBlend(transition, mix)}>
          <FramedShot shot={shot} track={camera} />
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }
  let incomingStyle = {opacity: mix};
  let wash = null;
  const color = transition.color ?? '#fff3d8';
  const glow = Math.sin(Math.PI * progress);

  if (transition.type === 'sky') {
    wash = <AbsoluteFill style={{
      background: `radial-gradient(ellipse at 24% 19%, ${color}, ${color}50 30%, transparent 68%)`,
      mixBlendMode: 'screen',
      opacity: glow * 0.34,
    }} />;
  }
  if (transition.type === 'flash') {
    wash = <AbsoluteFill style={{backgroundColor: color, opacity: glow * glow * 0.78}} />;
  }
  if (transition.type === 'foreground') {
    const left = transition.direction === 'left';
    const edge = 111 * mix - 5;
    const softMask = `linear-gradient(${left ? 'to left' : 'to right'}, #000 ${edge - 5}%, transparent ${edge + 5}%)`;
    incomingStyle = {maskImage: softMask, WebkitMaskImage: softMask};
    wash = <div style={{
      position: 'absolute', top: '-9%', bottom: '-9%', width: '12%',
      left: `${left ? 100 - edge - 6 : edge - 6}%`,
      background: `linear-gradient(to right, transparent, ${transition.color ?? '#172b2a'}, transparent)`,
      filter: `blur(${width * 0.009}px)`,
      transform: `skewX(${left ? -10 : 10}deg)`,
      opacity: glow * 0.65,
    }} />;
  }
  return (
    <AbsoluteFill style={{overflow: 'hidden'}}>
      <FramedShot shot={previous} track={previousEntry.camera} cameraFrame={previous.frames - 1}
        freezeContentAt={previous.frames - 1} />
      <AbsoluteFill style={incomingStyle}>
        <FramedShot shot={shot} track={camera} />
      </AbsoluteFill>
      {wash}
    </AbsoluteFill>
  );
}

function CampusFilm({film}) {
  const timeline = useMemo(() => buildTimeline(film.shots), [film.shots]);
  return (
    <AbsoluteFill style={{backgroundColor: '#091320', overflow: 'hidden'}}>
      {film.shots.map((shot, index) => (
        <Sequence key={shot.id} name={shot.id} from={timeline[index].start} durationInFrames={shot.frames}>
          <IncomingShot shot={shot} previous={film.shots[index - 1]} entry={timeline[index]}
            previousEntry={timeline[index - 1]} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
}

const placeholder = {width: 1280, height: 720, fps: 30, totalFrames: 1, shots: []};
registerRoot(() => (
  <Composition
    id="CampusFilm"
    component={CampusFilm}
    durationInFrames={1}
    fps={30}
    width={1280}
    height={720}
    defaultProps={{film: placeholder}}
    calculateMetadata={({props}) => ({
      width: props.film.width,
      height: props.film.height,
      fps: props.film.fps,
      durationInFrames: props.film.totalFrames,
    })}
  />
));
