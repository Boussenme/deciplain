import React from 'react';
import type { AccountKindOverview, AccountsOverview } from '../orchestratorTypes';
import { ARCHITECT } from '../roleNames';
import './CodingTools.css';

const MAKER: Record<string, string> = { codex: 'By OpenAI', claude_code: 'By Anthropic', antigravity: 'By Google' };

export type ToolState = 'ready' | 'sign_in' | 'missing';

/** Ready only once the account Deciplain would use has been checked and is signed in. */
export function toolState(kind: AccountKindOverview): ToolState {
  if (!kind.cli_installed) return 'missing';
  return kind.profiles.some((p) => p.active && p.status.sign_in === 'SIGNED_IN') ? 'ready' : 'sign_in';
}

export const readyTools = (a: AccountsOverview | null): AccountKindOverview[] =>
  !a || a.agents_unavailable_here ? [] : a.kinds.filter((k) => toolState(k) === 'ready');

const STATE_VIEW: Record<ToolState, { label: string; badge: string }> = {
  ready: { label: 'Ready', badge: 'badge-green' },
  sign_in: { label: 'Sign in needed', badge: 'badge-amber' },
  missing: { label: 'Not installed', badge: 'badge-slate' },
};

export const CodingToolList: React.FC<{ accounts: AccountsOverview; onOpenAccounts: () => void }> = ({ accounts, onOpenAccounts }) => (
  <ul className="coding-tools" data-testid="coding-tools">
    {accounts.kinds.map((k) => {
      const state = toolState(k);
      return (
        <li key={k.kind}>
          <span>
            <strong>{k.display_name}</strong>
            <small>{MAKER[k.kind]} · uses your own account</small>
          </span>
          <span className={`badge ${STATE_VIEW[state].badge}`}>{STATE_VIEW[state].label}</span>
          {state === 'missing' && (
            <a href={k.install_url} target="_blank" rel="noopener noreferrer" aria-label={`How to install ${k.display_name}`}>
              How to install
            </a>
          )}
          {state === 'sign_in' && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onOpenAccounts} aria-label={`Sign in to ${k.display_name}`}>
              Sign in
            </button>
          )}
        </li>
      );
    })}
  </ul>
);

/** Said in the same words wherever tools are mentioned. */
export const NO_TOOLS_NEEDED = `Without them, the ${ARCHITECT} writes the code itself with the model you chose.`;
