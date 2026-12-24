/**
 * Deciplain identity: the DP monogram with the name, a G for the Guide and an A for the Architect.
 * Pure inline SVG from brandPaths.ts (generated; no external assets). The two role badges keep their own colours.
 */
import { BRAND } from './brandPaths';
import React from 'react';

export type OrbKind = 'sol' | 'luna' | 'agent' | 'duo';
type Role = 'guide' | 'architect';

/** The role's logo: its letter in its own round badge. */
function RoleBadge({ role }: { role: Role }) {
  const { badge, ink, circle, path } = BRAND[role];
  const { cx, cy, r } = circle;
  return (
    <svg width="100%" height="100%" viewBox={`${cx - r} ${cy - r} ${2 * r} ${2 * r}`} aria-hidden="true">
      <circle cx={cx} cy={cy} r={r} fill={badge} />
      <path fillRule="evenodd" d={path} fill={ink} />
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
  return (
    <span
      className={`orb orb-${kind}${thinking ? ' orb-thinking' : ''}${className ? ` ${className}` : ''}`}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      {kind === 'sol' ? (
        <RoleBadge role="architect" />
      ) : kind === 'luna' || kind === 'duo' ? (
        <RoleBadge role="guide" />
      ) : (
        (initial || 'A').slice(0, 1).toUpperCase()
      )}
    </span>
  );
}

/** The DP monogram alone, in the current text colour of the brand. */
export function DeciplainMark({ size = 28 }: { size?: number }) {
  const [x, y, w, h] = BRAND.mark.box;
  return (
    <svg width={(size * w) / h} height={size} viewBox={`${x} ${y} ${w} ${h}`} aria-hidden="true" style={{ flexShrink: 0 }}>
      <path fillRule="evenodd" d={BRAND.mark.path} style={{ fill: 'var(--wordmark, #F0EEF1)' }} />
    </svg>
  );
}

/** Monogram + the name "Deciplain". */
export function DeciplainLockup({ height = 24, label = 'Deciplain' }: { height?: number; label?: string | null }) {
  const [x, y, w, h] = BRAND.lockup.box;
  return (
    <svg
      width={(height * w) / h}
      height={height}
      viewBox={`${x} ${y} ${w} ${h}`}
      role={label ? 'img' : undefined}
      aria-label={label ?? undefined}
      aria-hidden={label ? undefined : true}
      style={{ flexShrink: 0, fill: 'var(--wordmark, #F0EEF1)' }}
    >
      <path fillRule="evenodd" d={BRAND.mark.path} />
      <g transform={BRAND.lockup.wordmarkTransform}>
        <path fillRule="evenodd" d={BRAND.wordmark.path} />
      </g>
    </svg>
  );
}
