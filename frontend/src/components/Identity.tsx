/**
 * Luna & Sol visual identity: Sol (Architect) is the sun as the hinge of a drafting compass, Luna (Guide) is a
 * crescent moon that speaks.
 * Pure inline SVG (no external assets). Colour comes from CSS (.orb-sol / .orb-luna).
 */
import { BRAND } from './brandPaths';
import React from 'react';

export type OrbKind = 'sol' | 'luna' | 'agent' | 'duo';

/** The Architect: a drafting compass whose hinge is the sun. */
export function SolGlyph({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        fillRule="evenodd"
        d="M12 1.9a3.9 3.9 0 0 1 2.5 6.9l5.6 11.9a.9.9 0 0 1-1.6.8L12 11.2 5.5 21.5a.9.9 0 0 1-1.6-.8L9.5 8.8A3.9 3.9 0 0 1 12 1.9zm0 2.3a1.6 1.6 0 1 0 0 3.2 1.6 1.6 0 0 0 0-3.2z"
        fill="currentColor"
      />
    </svg>
  );
}

/** The Guide: a crescent moon that is also a speech bubble. */
export function LunaGlyph({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M11.2 2.7a.8.8 0 0 1 .62 1.38 6.6 6.6 0 0 0 8.1 10.35.8.8 0 0 1 1.2.92A9.6 9.6 0 0 1 7.6 20.3l-3.9 1.05a.7.7 0 0 1-.86-.86l1.05-3.9A9.6 9.6 0 0 1 11.2 2.7z"
        fill="currentColor"
      />
    </svg>
  );
}

/** Round collaborator mark. `thinking` adds an orbiting ring while a reply is being written. */
export function Orb({
  kind,
  size = 28,
  thinking = false,
  initial,
  className = '',
}: {
  kind: OrbKind;
  size?: number;
  thinking?: boolean;
  initial?: string;
  className?: string;
}) {
  const glyph = Math.round(size * 0.64);
  return (
    <span
      className={`orb orb-${kind}${thinking ? ' orb-thinking' : ''}${className ? ` ${className}` : ''}`}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      {kind === 'sol' ? (
        <SolGlyph size={glyph} />
      ) : kind === 'luna' || kind === 'duo' ? (
        <LunaGlyph size={glyph} />
      ) : (
        (initial || 'A').slice(0, 1).toUpperCase()
      )}
    </span>
  );
}

/** Empty-conversation illustration: Sol at the centre, Luna on a slow orbit. */
export function OrbitScene() {
  return (
    <div className="orbit-scene" aria-hidden="true">
      <span className="orbit-ring orbit-ring-outer" />
      <span className="orbit-ring orbit-ring-inner" />
      <Orb kind="sol" size={52} className="orbit-sun" />
      <span className="orbit-track">
        <Orb kind="luna" size={26} className="orbit-moon" />
      </span>
    </div>
  );
}

/** Product mark: an eclipse — the moon passing across the sun. */
/** Deciplain mark: a stem (discipline) + Luna's crescent that closes it into a D + Sol in the counter. */
function MarkShapes({ id }: { id: string }) {
  const { stem, crescent, sun } = BRAND.mark;
  return (
    <>
      <rect x={stem.x} y={stem.y} width={stem.w} height={stem.h} rx={stem.r} fill="#EEF0F6" />
      <path d={crescent} fill={`url(#dc-${id})`} />
      <circle cx={sun.cx} cy={sun.cy} r={sun.r} fill={`url(#ds-${id})`} />
    </>
  );
}

function BrandGradients({ id }: { id: string }) {
  return (
    <defs>
      <linearGradient id={`dc-${id}`} x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="#F6F7FC" />
        <stop offset="1" stopColor="#C3C9E8" />
      </linearGradient>
      <linearGradient id={`ds-${id}`} x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="#F2DDB4" />
        <stop offset="1" stopColor="#CB9658" />
      </linearGradient>
      <linearGradient id={`dl-${id}`} x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="#E7EAF8" />
        <stop offset="1" stopColor="#9AA3D2" />
      </linearGradient>
    </defs>
  );
}

export function DeciplainMark({ size = 28 }: { size?: number }) {
  const id = React.useId().replace(/:/g, '');
  const [x, y, w, h] = BRAND.mark.box;
  return (
    <svg
      width={(size * w) / h}
      height={size}
      viewBox={`${x - 1} ${y - 1} ${w + 2} ${h + 2}`}
      aria-hidden="true"
      style={{ flexShrink: 0 }}
    >
      <BrandGradients id={id} />
      <MarkShapes id={id} />
    </svg>
  );
}

/** Mark + "Deciplain" wordmark. The dots of the two i's are Luna (first) and Sol (second). */
export function DeciplainLockup({ height = 24, label = 'Deciplain' }: { height?: number; label?: string | null }) {
  const id = React.useId().replace(/:/g, '');
  const [x, y, w, h] = BRAND.lockup.box;
  const dots = BRAND.wordmark.dots;
  return (
    <svg
      width={(height * w) / h}
      height={height}
      viewBox={`${x} ${y} ${w} ${h}`}
      role={label ? 'img' : undefined}
      aria-label={label ?? undefined}
      aria-hidden={label ? undefined : true}
      style={{ flexShrink: 0 }}
    >
      <BrandGradients id={id} />
      <g transform={BRAND.lockup.markTransform}>
        <MarkShapes id={id} />
      </g>
      <g transform={BRAND.lockup.wordmarkTransform}>
        <path d={BRAND.wordmark.path} fill="#EEF0F6" />
        {dots.map((d, i) => (
          <circle key={i} cx={d.cx} cy={d.cy} r={d.r} fill={i === 0 ? `url(#dl-${id})` : `url(#ds-${id})`} />
        ))}
      </g>
    </svg>
  );
}
