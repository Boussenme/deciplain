import React, { useEffect, useState } from 'react';
import { orchestratorApi } from '../orchestratorApi';
import type { BuildLive } from '../orchestratorTypes';
import { AccessibleModal } from './AccessibleModal';

const REFRESH_MS = 3000;

function sinceText(utc: string | null): string {
  const minutes = utc ? Math.floor((Date.now() - new Date(utc).getTime()) / 60000) : NaN;
  if (!Number.isFinite(minutes) || minutes < 1) return '';
  return minutes < 60 ? ` · ${minutes} min` : ` · ${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

const clock = (utc: string) => new Date(utc).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

/** One file of the running work. It is read again while it is open, so new lines appear by themselves. */
const FileWindow: React.FC<{ projectId: string; messageId: string; path: string; onClose: () => void }> = ({ projectId, messageId, path, onClose }) => {
  const [text, setText] = useState<string | null>(null);
  const [note, setNote] = useState('Opening…');
  useEffect(() => {
    let on = true;
    let timer = 0;
    const read = async () => {
      try {
        const f = await orchestratorApi.getBuildRunFile(projectId, messageId, path);
        if (!on) return;
        setText(f.text);
        setNote(f.text === null ? 'This file is not text, so it cannot be shown here.' : f.shortened ? 'Only the first part is shown.' : '');
      } catch {
        if (on) setNote('This file is not there right now. It may be moving to your folder.');
      }
      if (on) timer = window.setTimeout(() => void read(), REFRESH_MS);
    };
    void read();
    return () => {
      on = false;
      window.clearTimeout(timer);
    };
  }, [projectId, messageId, path]);
  return (
    <AccessibleModal open title={path} onClose={onClose}>
      {note && <p className="build-run-quiet">{note}</p>}
      {text !== null && <pre className="build-live-file" tabIndex={0} data-testid="live-file-text">{text}</pre>}
    </AccessibleModal>
  );
};

/** Who works on what, the last steps, and the files so far. */
export const LiveWork: React.FC<{ live: BuildLive; projectId: string; messageId: string }> = ({ live, projectId, messageId }) => {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section className="build-live" aria-label="Happening now" aria-live="off" data-testid="live-work">
      {live.who && (
        <p>
          <strong>Now:</strong> {live.who} {live.doing}
          <span className="build-run-quiet">{sinceText(live.since_utc)}{live.model ? ` · AI model: ${live.model}` : ''}</span>
        </p>
      )}
      {live.also && (
        <p data-testid="live-also">
          <strong>At the same time:</strong> {live.also.who} already works on “{live.also.title}”
          <span className="build-run-quiet">{sinceText(live.also.since_utc)}</span>
        </p>
      )}
      {live.steps.length > 0 && (
        <ol className="build-live-steps">
          {live.steps.map((s, i) => (
            <li key={`${s.at_utc}-${i}`}>
              <time dateTime={s.at_utc}>{clock(s.at_utc)}</time>
              <span className="break-anywhere">{s.kind === 'says' ? `“${s.text}”` : s.text}</span>
            </li>
          ))}
        </ol>
      )}
      {live.files_total > 0 && (
        <details>
          <summary>Files so far ({live.files_total})</summary>
          <ul className="build-live-files">
            {live.files.map((f) => (
              <li key={f.path}>
                <button type="button" onClick={() => setOpen(f.path)} data-testid="live-file">{f.path}</button>
                <span className="build-run-quiet">{f.ready ? 'ready, in your folder' : 'being made'}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {open && <FileWindow projectId={projectId} messageId={messageId} path={open} onClose={() => setOpen(null)} />}
    </section>
  );
};
