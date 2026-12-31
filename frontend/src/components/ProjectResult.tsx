import { useEffect, useState } from 'react';
import { ExternalLink, FolderOpen, LoaderCircle, SlidersHorizontal } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { BuildRun } from '../orchestratorTypes';
import { buildRecoveryFor } from './BuildRunCard';
import { SafeContentRenderer } from './SafeContentRenderer';
import './ProjectResult.css';

type Action = 'preview' | 'control' | 'folder';
type Actions = { preview: boolean; control: boolean };

interface Props {
  projectId: string;
  run?: BuildRun;
  report: string;
  onRecover?: (request: string) => void;
  busy: boolean;
}

export function ProjectResult({ projectId, run, report, onRecover, busy }: Props) {
  const [actions, setActions] = useState<Actions | null>(null);
  const [pending, setPending] = useState<Action | null>(null);
  const [notice, setNotice] = useState<{ text: string; url?: string }>();

  useEffect(() => {
    let active = true;
    setActions(null);
    setNotice(undefined);
    orchestratorApi.getProjectResultActions(projectId)
      .then((result) => { if (active) setActions(result); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [projectId]);

  const open = async (action: Action) => {
    setPending(action);
    setNotice(undefined);
    try {
      if (action === 'folder') {
        const result = await orchestratorApi.openProjectFolder(projectId);
        setNotice({ text: result.opened ? 'Project folder opened.' : `Open this folder in your file manager: ${result.folder}` });
        return;
      }
      const result = action === 'preview' ? await orchestratorApi.openProject(projectId) : await orchestratorApi.openControlPage(projectId);
      if (result.kind === 'page') {
        setNotice({ text: result.opened ? 'Opened in your browser.' : 'Open this address in your browser.', url: result.url });
      } else if (result.kind === 'folder') {
        setActions({ preview: false, control: actions?.control ?? false });
        setNotice({ text: result.opened ? 'Project folder opened.' : `Open this folder in your file manager: ${result.folder ?? ''}` });
      } else {
        setNotice({ text: result.problem || (action === 'preview' ? 'The preview could not be opened.' : 'The control page could not start.') });
      }
    } catch {
      setNotice({ text: 'The app could not open this right now. Try again.' });
    } finally {
      setPending(null);
    }
  };

  const phase = run?.final?.phase;
  const title = phase === 'QUALITY_INCOMPLETE' ? 'Needs work'
    : phase === 'QUALITY_UNVERIFIED' ? 'Verification incomplete'
    : phase === 'FINISHED' && run?.final?.verified ? 'Verified build'
    : 'Build result';
  const findings = run?.final?.quality_findings ?? [];
  const review = run?.look?.workflow_checks ?? [];
  const setup = run?.look?.only_you ?? [];
  const tests = run?.final?.tests_passed;
  const hasPreview = actions?.preview !== false;
  const recovery = phase && onRecover ? buildRecoveryFor(phase) : null;

  return (
    <section className="project-result" aria-label="Build result" data-testid="project-result">
      <div className="project-result-heading">
        <strong>{title}</strong>
        {typeof tests === 'number' && tests > 0 && <span>{tests} {tests === 1 ? 'test' : 'tests'} passed</span>}
      </div>
      <div className="project-result-actions">
        {hasPreview && (
          <button type="button" className="btn btn-primary btn-sm" disabled={pending !== null} onClick={() => void open('preview')} data-testid="open-project-btn">
            {pending === 'preview' ? <LoaderCircle size={14} className="build-run-spin" aria-hidden="true" /> : <ExternalLink size={14} aria-hidden="true" />}
            {pending === 'preview' ? 'Opening…' : actions ? 'Open preview' : 'Open project'}
          </button>
        )}
        <button type="button" className={`btn ${hasPreview ? 'btn-secondary' : 'btn-primary'} btn-sm`} disabled={pending !== null} onClick={() => void open('folder')} data-testid="open-folder-btn">
          <FolderOpen size={14} aria-hidden="true" /> Open folder
        </button>
        {actions?.control && (
          <button type="button" className="btn btn-secondary btn-sm" disabled={pending !== null} onClick={() => void open('control')} data-testid="open-control-btn">
            {pending === 'control' ? <LoaderCircle size={14} className="build-run-spin" aria-hidden="true" /> : <SlidersHorizontal size={14} aria-hidden="true" />}
            {pending === 'control' ? 'Starting…' : 'Control page'}
          </button>
        )}
        {recovery && onRecover && (
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => onRecover(recovery.request)} data-testid="recover-build-btn">
            {recovery.label}
          </button>
        )}
      </div>
      {notice && (
        <p className="project-result-notice" role="status">
          {notice.text}{notice.url && <> <a href={notice.url} target="_blank" rel="noreferrer">{notice.url}</a></>}
        </p>
      )}
      {findings.length > 0 && <ul className="project-result-findings" aria-label="Open findings">{findings.map((finding) => <li key={finding}>{finding}</li>)}</ul>}
      {setup.length > 0 && (
        <details className="project-result-details">
          <summary>What needs your setup</summary>
          <ul>{setup.map((item, i) => <li key={i}>{item}</li>)}</ul>
        </details>
      )}
      <details className="project-result-details">
        <summary>Build report</summary>
        {review.length > 0 && (
          <div className="project-result-review">
            <strong>Reviewer observations</strong>
            <ul>{review.map((item, i) => <li key={i}>{item}</li>)}</ul>
          </div>
        )}
        <SafeContentRenderer content={report} />
      </details>
    </section>
  );
}
