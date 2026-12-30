import React, { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronDown, ChevronUp, FileText, Folder, RefreshCw, X } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { WorkspaceChange, WorkspaceEvent, WorkspaceFileEntry } from '../orchestratorTypes';
import { AccessibleModal } from './AccessibleModal';
import './WorkspaceTools.css';

const ProjectTerminal = React.lazy(() => import('./ProjectTerminal').then(module => ({ default: module.ProjectTerminal })));

export type ConsoleTab = 'terminal' | 'output' | 'problems';
export type FileBrowserTab = 'files' | 'changes';
const consoleTabs: { id: ConsoleTab; label: string }[] = [
  { id: 'terminal', label: 'Terminal' },
  { id: 'output', label: 'Agent output' },
  { id: 'problems', label: 'Problems' },
];
const fileTabs: { id: FileBrowserTab; label: string }[] = [
  { id: 'files', label: 'Files' },
  { id: 'changes', label: 'Changes' },
];

const errorText = (reason: unknown) => reason instanceof Error ? reason.message : 'The request could not be completed.';
const agentNames: Record<string, string> = { claude_code: 'Claude Code', antigravity: 'Antigravity', codex: 'Codex' };

function eventLabel(entry: WorkspaceEvent) {
  const value = entry.severity || entry.agent_kind || entry.kind;
  return agentNames[value] || value.toLowerCase().replace(/_/g, ' ').replace(/^./, char => char.toUpperCase());
}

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
  const filtered = entries.filter(entry => `${entry.summary} ${eventLabel(entry)} ${entry.kind} ${entry.task_id || ''}`.toLowerCase().includes(query));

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
              <span className="workspace-event-kind">{[eventLabel(entry), entry.task_id].filter(Boolean).join(' · ')}</span>
              <span className="workspace-event-summary">{entry.summary}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function TextPreview({ projectId, path, diff, onBack }: { projectId: string; path: string; diff: boolean; onBack: () => void }) {
  const [preview, setPreview] = useState<{ text: string | null; truncated: boolean } | null>(null);
  const [error, setError] = useState('');
  const backButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    let alive = true;
    setPreview(null);
    setError('');
    const promise = diff ? orchestratorApi.getWorkspaceDiff(projectId, path) : orchestratorApi.getWorkspaceFile(projectId, path);
    promise.then(result => { if (alive) setPreview(result); }).catch(reason => { if (alive) setError(errorText(reason)); });
    return () => { alive = false; };
  }, [projectId, path, diff]);

  useEffect(() => {
    const button = backButton.current;
    if (button && window.matchMedia('(max-width: 600px)').matches) button.focus({ preventScroll: true });
  }, []);

  return (
    <div className="workspace-preview">
      <div className="workspace-preview-heading">
        <button ref={backButton} type="button" className="btn btn-ghost btn-sm workspace-preview-back" onClick={onBack}><ArrowLeft size={14} aria-hidden /> Back</button>
        <div className="workspace-preview-title" title={path}>{path}</div>
      </div>
      {error ? <p className="workspace-tool-error" role="alert">{error}</p> : !preview ? <p className="workspace-tool-empty">Loading…</p> : (
        <>
          {preview.truncated && <p className="workspace-tool-note">Only part of this file is shown.</p>}
          {preview.text === null ? <p className="workspace-tool-empty">{diff ? 'No saved comparison is available for this change.' : 'This file cannot be shown as text.'}</p> : (
            <pre tabIndex={0} className={diff ? 'workspace-diff' : undefined} aria-label={diff ? 'File diff' : 'File contents'}>{diff ? preview.text.replace(/\n$/, '').split('\n').map((line, index) => {
              const kind = line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@') ? 'header'
                : line.startsWith('+') ? 'added' : line.startsWith('-') ? 'removed' : '';
              return <span key={index} className={kind ? `workspace-diff-${kind}` : undefined}>{line}</span>;
            }) : preview.text || '(Empty)'}</pre>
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
  const selectedRow = useRef<HTMLButtonElement>(null);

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
      <div className={`workspace-file-split${selected ? ' has-preview' : ''}`}>
        <div className="workspace-file-list" aria-label="Project files">
          {entries.map(entry => (
            <button type="button" key={entry.path} ref={selected === entry.path ? selectedRow : undefined} aria-pressed={entry.kind === 'file' ? selected === entry.path : undefined} onClick={() => entry.kind === 'directory' ? openDirectory(entry.path) : setSelected(entry.path)}>
              {entry.kind === 'directory' ? <Folder size={15} aria-hidden /> : <FileText size={15} aria-hidden />}
              <span>{entry.name}</span>
            </button>
          ))}
          {loading && <p className="workspace-tool-empty">Loading files…</p>}
          {!loading && !error && !entries.length && <p className="workspace-tool-empty">No files to show.</p>}
          {next !== null && <button type="button" disabled={loading} onClick={() => setOffset(next)}>Show more files</button>}
          {truncated && next === null && <p className="workspace-tool-note">This listing is limited.</p>}
        </div>
        {selected ? <TextPreview key={`${selected}:${refresh}`} projectId={projectId} path={selected} diff={false} onBack={() => {
          const row = selectedRow.current;
          setSelected('');
          requestAnimationFrame(() => row?.focus());
        }} /> : <div className="workspace-preview workspace-tool-empty">Select a file to inspect it.</div>}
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
  const selectedRow = useRef<HTMLButtonElement>(null);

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
      <div className={`workspace-file-split${selected ? ' has-preview' : ''}`}>
        <div className="workspace-file-list" aria-label="Changed files">
          {entries.map(entry => (
            <button type="button" key={entry.path} ref={selected === entry.path ? selectedRow : undefined} aria-pressed={selected === entry.path} onClick={() => setSelected(entry.path)}>
              <span>{entry.path}</span><span className="workspace-change-status">{changeLabel(entry.status)}</span>
            </button>
          ))}
          {loading && <p className="workspace-tool-empty">Loading changes…</p>}
          {!loading && !error && !entries.length && <p className="workspace-tool-empty">No changes recorded.</p>}
          {next !== null && <button type="button" disabled={loading} onClick={() => setOffset(next)}>Show more changes</button>}
          {truncated && next === null && <p className="workspace-tool-note">This listing is limited.</p>}
        </div>
        {selected ? <TextPreview key={`${selected}:${refresh}`} projectId={projectId} path={selected} diff onBack={() => {
          const row = selectedRow.current;
          setSelected('');
          requestAnimationFrame(() => row?.focus());
        }} /> : <div className="workspace-preview workspace-tool-empty">Select a change to inspect it.</div>}
      </div>
    </div>
  );
}

function changeLabel(status: string) {
  if (status === 'reported') return 'Reported';
  if (status === '??') return 'Untracked';
  if (['DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'].includes(status)) return 'Conflict';
  if (status.includes('R')) return 'Renamed';
  if (status.includes('D')) return 'Deleted';
  if (status.includes('A')) return 'Added';
  if (status.includes('M')) return 'Modified';
  if (status.includes('C')) return 'Copied';
  if (status.includes('T')) return 'Type changed';
  return status;
}

function ToolTabs<T extends string>({ tabs, active, onSelect, name, id }: {
  tabs: { id: T; label: string }[]; active: T; onSelect: (tab: T) => void; name: string; id: string;
}) {
  return (
    <div className="workspace-tools-tabs" role="tablist" aria-label={name} onKeyDown={event => {
      const index = tabs.findIndex(tab => tab.id === active);
      const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length
        : event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length
        : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : -1;
      if (next < 0) return;
      event.preventDefault();
      onSelect(tabs[next].id);
      document.getElementById(`${id}-${tabs[next].id}`)?.focus();
    }}>
      {tabs.map(tab => (
        <button key={tab.id} id={`${id}-${tab.id}`} type="button" role="tab" aria-selected={active === tab.id}
          aria-controls={`${id}-body`} tabIndex={active === tab.id ? 0 : -1} onClick={() => onSelect(tab.id)}>{tab.label}</button>
      ))}
    </div>
  );
}

export function WorkspaceConsole({ projectId, visible, active, height, onSelect, onClose, onResize }: {
  projectId: string; visible: boolean; active: ConsoleTab | null; height: number;
  onSelect: (tab: ConsoleTab) => void; onClose: () => void; onResize: (height: number) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [dragHeight, setDragHeight] = useState<number | null>(null);
  const [availableHeight, setAvailableHeight] = useState(0);
  const panel = useRef<HTMLElement>(null);
  const drag = useRef<{ pointerId: number; startY: number; startHeight: number; height: number | null } | null>(null);
  const [terminalLoaded, setTerminalLoaded] = useState(false);
  const [terminalActions, setTerminalActions] = useState<HTMLDivElement | null>(null);
  useEffect(() => { if (active === 'terminal') setTerminalLoaded(true); }, [active]);
  const shown = visible && active !== null;
  useEffect(() => {
    if (shown) document.querySelector<HTMLButtonElement>('#project-console [aria-selected="true"]')?.focus({ preventScroll: true });
  }, [shown]);

  useLayoutEffect(() => {
    if (!shown) {
      drag.current = null;
      setDragHeight(null);
      return;
    }
    const workspace = panel.current?.parentElement;
    if (!workspace) return;
    const measure = () => setAvailableHeight(workspace.clientHeight);
    const observer = new ResizeObserver(measure);
    observer.observe(workspace);
    measure();
    return () => observer.disconnect();
  }, [shown]);

  const maxHeight = Math.max(1, availableHeight - Math.max(64, Math.ceil(availableHeight * .1)));
  const minHeight = Math.min(112, maxHeight);
  const clampHeight = (value: number) => Math.min(maxHeight, Math.max(minHeight, Math.round(value)));
  const defaultHeight = Math.min(390, Math.max(220, window.innerHeight * .34));
  const panelHeight = clampHeight(expanded ? maxHeight : (dragHeight ?? (height || defaultHeight)));

  function endDrag(event: React.PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (!current || current.pointerId !== event.pointerId) return;
    drag.current = null;
    if (current.height !== null) onResize(current.height);
    setDragHeight(null);
  }

  return (
    <aside ref={panel} id="project-console" className="workspace-tools workspace-console" aria-label="Project console" hidden={!shown}
      style={availableHeight > 0 ? { height: panelHeight } : undefined}>
      {shown && <div
        className="workspace-console-resize"
        role="separator"
        aria-label="Resize console height"
        aria-orientation="horizontal"
        aria-controls="console-tab-body"
        aria-valuemin={minHeight}
        aria-valuemax={maxHeight}
        aria-valuenow={panelHeight}
        aria-valuetext={`${panelHeight} pixels`}
        title="Drag up or down to resize"
        tabIndex={0}
        data-resizing={dragHeight !== null}
        onPointerDown={event => {
          if (event.button !== 0 || drag.current || !panel.current) return;
          event.preventDefault();
          event.currentTarget.setPointerCapture(event.pointerId);
          drag.current = { pointerId: event.pointerId, startY: event.clientY, startHeight: panel.current.offsetHeight, height: null };
        }}
        onPointerMove={event => {
          const current = drag.current;
          if (!current || current.pointerId !== event.pointerId) return;
          const delta = current.startY - event.clientY;
          if (!delta && current.height === null) return;
          current.height = clampHeight(current.startHeight + delta);
          setExpanded(false);
          setDragHeight(current.height);
        }}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onLostPointerCapture={endDrag}
        onKeyDown={event => {
          const step = event.shiftKey ? 48 : 16;
          const next = event.key === 'ArrowUp' ? panelHeight + step : event.key === 'ArrowDown' ? panelHeight - step
            : event.key === 'Home' ? minHeight : event.key === 'End' ? maxHeight : null;
          if (next === null) return;
          event.preventDefault();
          setExpanded(false);
          onResize(clampHeight(next));
        }}
      />}
      {shown && <div className="workspace-tools-bar">
        <ToolTabs tabs={consoleTabs} active={active} onSelect={onSelect} name="Console views" id="console-tab" />
        {active === 'terminal' && <div className="workspace-console-actions" ref={setTerminalActions} />}
        <button type="button" className="workspace-small-icon" aria-label={expanded ? 'Restore panel height' : 'Expand panel height'} title={expanded ? 'Restore panel height' : 'Expand panel height'} onClick={() => setExpanded(value => !value)}>{expanded ? <ChevronDown size={16} aria-hidden /> : <ChevronUp size={16} aria-hidden />}</button>
        <button type="button" className="workspace-small-icon" aria-label="Hide console" title="Hide console" onClick={onClose}><X size={16} aria-hidden /></button>
      </div>}
      <div className="workspace-tools-body" id="console-tab-body" role="tabpanel" aria-labelledby={shown ? `console-tab-${active}` : undefined}>
        {shown && (active === 'output' || active === 'problems') && <EventPanel key={active} projectId={projectId} kind={active} />}
        {terminalLoaded && <Suspense fallback={shown && active === 'terminal' ? <p className="workspace-tool-empty">Loading terminal…</p> : null}>
          <ProjectTerminal projectId={projectId} visible={shown && active === 'terminal'} actions={terminalActions} />
        </Suspense>}
      </div>
    </aside>
  );
}

export function ProjectFileBrowser({ projectId, active, onSelect, onClose }: {
  projectId: string; active: FileBrowserTab; onSelect: (tab: FileBrowserTab) => void; onClose: () => void;
}) {
  return (
    <AccessibleModal open title="Project files" className="workspace-browser-dialog" onClose={onClose}>
      <section className="workspace-tools workspace-browser" aria-label="Project file browser">
        <div className="workspace-tools-bar">
          <ToolTabs tabs={fileTabs} active={active} onSelect={onSelect} name="File views" id="browser-tab" />
        </div>
        <div className="workspace-tools-body" id="browser-tab-body" role="tabpanel" aria-labelledby={`browser-tab-${active}`}>
          {active === 'files' ? <FilesPanel projectId={projectId} /> : <ChangesPanel projectId={projectId} />}
        </div>
      </section>
    </AccessibleModal>
  );
}
