import React, { Suspense, useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, FileText, Folder, RefreshCw, TerminalSquare } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { WorkspaceChange, WorkspaceEvent, WorkspaceFileEntry } from '../orchestratorTypes';
import './WorkspaceTools.css';

const ProjectTerminal = React.lazy(() => import('./ProjectTerminal').then(module => ({ default: module.ProjectTerminal })));

type ToolTab = 'output' | 'problems' | 'terminal' | 'files' | 'changes';
const tabs: { id: ToolTab; label: string }[] = [
  { id: 'output', label: 'Agent output' },
  { id: 'problems', label: 'Problems' },
  { id: 'terminal', label: 'Terminal' },
  { id: 'files', label: 'Files' },
  { id: 'changes', label: 'Changes' },
];

const errorText = (reason: unknown) => reason instanceof Error ? reason.message : 'The request could not be completed.';

function EventPanel({ projectId, kind }: { projectId: string; kind: 'output' | 'problems' }) {
  const [entries, setEntries] = useState<WorkspaceEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [follow, setFollow] = useState(true);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    let timer = 0;
    let cursor = 0;
    const read = async () => {
      let delay = 2000;
      try {
        const page = await orchestratorApi.getWorkspaceEvents(projectId, kind, cursor);
        if (!alive) return;
        cursor = page.next_cursor;
        if (page.entries.length) setEntries(previous => {
          const combined = new Map(previous.map(entry => [entry.id, entry]));
          page.entries.forEach(entry => combined.set(entry.id, entry));
          return Array.from(combined.values()).slice(-500);
        });
        setError('');
        if (page.has_more) delay = 100;
      } catch (reason) {
        if (alive) setError(errorText(reason));
      } finally {
        if (alive) {
          setLoading(false);
          timer = window.setTimeout(() => void read(), delay);
        }
      }
    };
    void read();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [projectId, kind]);

  useEffect(() => {
    if (follow && list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [entries, follow]);

  const query = search.trim().toLowerCase();
  const filtered = entries.filter(entry => `${entry.summary} ${entry.kind} ${entry.task_id || ''} ${entry.agent_kind || ''} ${entry.severity || ''}`.toLowerCase().includes(query));

  return (
    <div className="workspace-tool-view">
      <div className="workspace-tool-toolbar">
        <input type="search" aria-label={`Filter ${kind === 'output' ? 'agent output' : 'problems'}`} placeholder="Filter recent events" value={search} onChange={event => setSearch(event.target.value)} />
        <label className="workspace-follow"><input type="checkbox" checked={follow} onChange={event => setFollow(event.target.checked)} /> Follow</label>
      </div>
      {error && <p className="workspace-tool-error" role="alert">{error} Retrying…</p>}
      <div className="workspace-event-list" ref={list} tabIndex={0} aria-label={kind === 'output' ? 'Recent agent events' : 'Recent problems'}>
        {loading ? <p className="workspace-tool-empty">Loading events…</p> : filtered.length === 0 ? (
          <p className="workspace-tool-empty">{query ? 'No matching events.' : kind === 'problems' ? 'No problems reported.' : 'Agent output will appear when work begins.'}</p>
        ) : filtered.map(entry => (
          <div className="workspace-event" key={entry.id}>
            <time dateTime={entry.created_at_utc}>{new Date(entry.created_at_utc).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</time>
            <div>
              <span className="workspace-event-kind">{[entry.severity, entry.agent_kind || entry.kind, entry.task_id].filter(Boolean).join(' · ')}</span>
              <span className="workspace-event-summary">{entry.summary}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function TextPreview({ projectId, path, diff }: { projectId: string; path: string; diff: boolean }) {
  const [preview, setPreview] = useState<{ text: string | null; truncated: boolean } | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    setPreview(null);
    setError('');
    const promise = diff ? orchestratorApi.getWorkspaceDiff(projectId, path) : orchestratorApi.getWorkspaceFile(projectId, path);
    promise.then(result => { if (alive) setPreview(result); }).catch(reason => { if (alive) setError(errorText(reason)); });
    return () => { alive = false; };
  }, [projectId, path, diff]);

  return (
    <div className="workspace-preview">
      <div className="workspace-preview-title" title={path}>{path}</div>
      {error ? <p className="workspace-tool-error" role="alert">{error}</p> : !preview ? <p className="workspace-tool-empty">Loading…</p> : (
        <>
          {preview.truncated && <p className="workspace-tool-note">Only part of this file is shown.</p>}
          {preview.text === null ? <p className="workspace-tool-empty">{diff ? 'No saved comparison is available for this change.' : 'This file cannot be shown as text.'}</p> : (
            <pre tabIndex={0} aria-label={diff ? 'File diff' : 'File contents'}>{preview.text || '(Empty)'}</pre>
          )}
        </>
      )}
    </div>
  );
}

function FilesPanel({ projectId }: { projectId: string }) {
  const [path, setPath] = useState('');
  const [selected, setSelected] = useState('');
  const [entries, setEntries] = useState<WorkspaceFileEntry[]>([]);
  const [offset, setOffset] = useState(0);
  const [next, setNext] = useState<number | null>(null);
  const [truncated, setTruncated] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError('');
    orchestratorApi.getWorkspaceFiles(projectId, path, offset).then(page => {
      if (!alive) return;
      setEntries(previous => offset === 0 ? page.entries : [...previous, ...page.entries]);
      setNext(page.next_offset);
      setTruncated(page.truncated);
    }).catch(reason => { if (alive) setError(errorText(reason)); }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [projectId, path, offset, refresh]);

  function openDirectory(directory: string) {
    setPath(directory);
    setSelected('');
    setEntries([]);
    setNext(null);
    setOffset(0);
  }

  function reload() { setOffset(0); setRefresh(value => value + 1); }

  return (
    <div className="workspace-tool-view">
      <div className="workspace-tool-toolbar">
        <button type="button" className="btn btn-ghost btn-sm" disabled={!path} onClick={() => openDirectory(path.split('/').slice(0, -1).join('/'))}>Up</button>
        <span className="workspace-current-path" title={path || 'Project folder'}>{path || 'Project folder'}</span>
        <button type="button" className="btn btn-icon" aria-label="Refresh files" disabled={loading} onClick={reload}><RefreshCw size={14} aria-hidden /></button>
      </div>
      {error && <p className="workspace-tool-error" role="alert">{error}</p>}
      <div className="workspace-file-split">
        <div className="workspace-file-list" aria-label="Project files">
          {entries.map(entry => (
            <button type="button" key={entry.path} aria-pressed={entry.kind === 'file' ? selected === entry.path : undefined} onClick={() => entry.kind === 'directory' ? openDirectory(entry.path) : setSelected(entry.path)}>
              {entry.kind === 'directory' ? <Folder size={15} aria-hidden /> : <FileText size={15} aria-hidden />}
              <span>{entry.name}</span>
            </button>
          ))}
          {loading && <p className="workspace-tool-empty">Loading files…</p>}
          {!loading && !error && !entries.length && <p className="workspace-tool-empty">No files to show.</p>}
          {next !== null && <button type="button" disabled={loading} onClick={() => setOffset(next)}>Show more files</button>}
          {truncated && next === null && <p className="workspace-tool-note">This listing is limited.</p>}
        </div>
        {selected ? <TextPreview projectId={projectId} path={selected} diff={false} /> : <div className="workspace-preview workspace-tool-empty">Select a file to inspect it.</div>}
      </div>
    </div>
  );
}

function ChangesPanel({ projectId }: { projectId: string }) {
  const [entries, setEntries] = useState<WorkspaceChange[]>([]);
  const [source, setSource] = useState<'git' | 'agent' | null>(null);
  const [offset, setOffset] = useState(0);
  const [next, setNext] = useState<number | null>(null);
  const [truncated, setTruncated] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError('');
    orchestratorApi.getWorkspaceChanges(projectId, offset).then(page => {
      if (!alive) return;
      setEntries(previous => offset === 0 ? page.entries : [...previous, ...page.entries]);
      setSource(page.source);
      setNext(page.next_offset);
      setTruncated(page.truncated);
    }).catch(reason => { if (alive) setError(errorText(reason)); }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [projectId, offset, refresh]);

  return (
    <div className="workspace-tool-view">
      <div className="workspace-tool-toolbar">
        <span>{source === 'agent' ? 'Files reported by coding agents' : 'Git changes'}</span>
        <button type="button" className="btn btn-icon" aria-label="Refresh changes" disabled={loading} onClick={() => { setOffset(0); setSelected(''); setRefresh(value => value + 1); }}><RefreshCw size={14} aria-hidden /></button>
      </div>
      {error && <p className="workspace-tool-error" role="alert">{error}</p>}
      <div className="workspace-file-split">
        <div className="workspace-file-list" aria-label="Changed files">
          {entries.map(entry => (
            <button type="button" key={entry.path} aria-pressed={selected === entry.path} onClick={() => setSelected(entry.path)}>
              <span>{entry.path}</span><span className="workspace-change-status">{entry.status}</span>
            </button>
          ))}
          {loading && <p className="workspace-tool-empty">Loading changes…</p>}
          {!loading && !error && !entries.length && <p className="workspace-tool-empty">No changes recorded.</p>}
          {next !== null && <button type="button" disabled={loading} onClick={() => setOffset(next)}>Show more changes</button>}
          {truncated && next === null && <p className="workspace-tool-note">This listing is limited.</p>}
        </div>
        {selected ? <TextPreview key={`${selected}:${refresh}`} projectId={projectId} path={selected} diff /> : <div className="workspace-preview workspace-tool-empty">Select a change to inspect it.</div>}
      </div>
    </div>
  );
}

export function WorkspaceTools({ projectId, visible }: { projectId: string; visible: boolean }) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState<ToolTab>('output');
  const [expanded, setExpanded] = useState(false);
  const [terminalVisited, setTerminalVisited] = useState(false);
  const toggle = (tab: ToolTab) => {
    if (tab === 'terminal') setTerminalVisited(true);
    setActive(tab);
    setOpen(current => tab !== active || !current);
  };

  return (
    <aside className={`workspace-tools${open ? ' is-open' : ''}${expanded && open ? ' is-tall' : ''}`} aria-label="Workspace tools" hidden={!visible}>
      <div className="workspace-tools-bar">
        <TerminalSquare size={15} aria-hidden className="workspace-tools-mark" />
        <div className="workspace-tools-tabs" aria-label="Workspace panels">
          {tabs.map(tab => (
            <button key={tab.id} type="button" className={open && active === tab.id ? 'is-active' : ''} aria-expanded={open && active === tab.id} onClick={() => toggle(tab.id)}>{tab.label}</button>
          ))}
        </div>
        {open && <button type="button" className="workspace-small-icon" aria-label={expanded ? 'Restore panel height' : 'Expand panel height'} onClick={() => setExpanded(value => !value)}>{expanded ? <ChevronDown size={16} aria-hidden /> : <ChevronUp size={16} aria-hidden />}</button>}
        <button type="button" className="workspace-small-icon" aria-label={open ? 'Collapse workspace tools' : 'Open workspace tools'} aria-expanded={open} onClick={() => setOpen(value => !value)}>{open ? <ChevronDown size={16} aria-hidden /> : <ChevronUp size={16} aria-hidden />}</button>
      </div>
      <div className="workspace-tools-body" hidden={!open}>
        {visible && open && (active === 'output' || active === 'problems') && <EventPanel key={active} projectId={projectId} kind={active} />}
        {terminalVisited && <Suspense fallback={active === 'terminal' ? <p className="workspace-tool-empty">Loading terminal…</p> : null}>
          <ProjectTerminal projectId={projectId} visible={visible && open && active === 'terminal'} />
        </Suspense>}
        {visible && open && active === 'files' && <FilesPanel projectId={projectId} />}
        {visible && open && active === 'changes' && <ChangesPanel projectId={projectId} />}
      </div>
    </aside>
  );
}
