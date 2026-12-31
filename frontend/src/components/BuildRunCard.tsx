import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, Check, Circle, ExternalLink, FolderOpen, LoaderCircle, SlidersHorizontal, Square } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { BuildLive, BuildRun, BuildRunState } from '../orchestratorTypes';
import { ARCHITECT } from '../roleNames';
import { LiveWork } from './LiveWork';
import './BuildRunCard.css';

const TOOL_NAMES: Record<string, string> = { codex: 'Codex', claude_code: 'Claude Code', antigravity: 'Antigravity' };
const LEVEL_LABEL = { easy: 'Easy task', normal: 'Normal task', design: 'Design task', hard: 'Hard task' };
const POLL_MS = 3000;
/** The phases in which work goes on, or goes on by itself later. */
const CAN_STOP = ['PLANNING', 'WAITING_TURN', 'BUILDING', 'LAST_LOOK', 'WAITING_PROVIDER', 'WAITING_LIMIT', 'WAITING_INTERNET'];

const pause = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));

/** Background work keeps the model and coding tools it was started with. When it is only waiting, it is stopped first, so
 *  the next start uses what was chosen since then. A running task is never interrupted. */
export async function stopWaitingWork(projectId: string): Promise<void> {
  let w = await orchestratorApi.getWorker(projectId);
  const waiting = ['SAFE_STOPPED', 'COMPLETED_VERIFIED', 'WAITING_FOR_EVENT'].includes(String(w.latest_worker?.status || '')) && !w.latest_worker?.current_task_id;
  if (!w.service_running || !waiting) return;
  await orchestratorApi.controlProjectWorker(projectId, 'stop');
  for (let i = 0; i < 30 && w.service_running; i += 1) {
    await pause(500);
    w = await orchestratorApi.getWorker(projectId);
  }
}

const COST_TEXT = 'A request failed, and the provider did not say whether it cost money. Nothing more is sent until you have looked at your account there.';

type Action = 'checked' | 'continue' | 'now' | 'again' | 'providers' | 'decisions' | 'tasks' | 'governance';
const ACTION_LABEL: Record<Action, string> = {
  checked: 'I checked, go on',
  continue: 'Continue',
  now: 'Try now',
  again: 'Try again',
  providers: 'Choose another model',
  decisions: 'Answer',
  tasks: 'See what happened',
  governance: 'Open Project controls',
};

function gaveUpText(state: BuildRunState): string {
  switch (state.reason) {
    case 'ANSWER_UNREADABLE':
      return `The files of one task are good and passed their tests, but Deciplain could not read the ${ARCHITECT}’s answer about them, so the work stopped. The files are saved. Continue goes on from them.`;
    case 'REFUSED':
      return `One task passed its tests, but the ${ARCHITECT} did not accept it, also after a correction${state.reason_text ? `: “${state.reason_text}”` : '.'} The files are saved. Continue goes on from them.`;
    default:
      return 'One task did not pass its checks, also after corrections, so the work stopped safely. Finished tasks are kept.';
  }
}

/** " at 18:05", in the owner's own time. Nothing when it is due already. */
function clockOf(epoch?: number): string {
  if (!epoch || epoch * 1000 <= Date.now()) return ' in a moment';
  const at = new Date(epoch * 1000);
  const today = at.toDateString() === new Date().toDateString();
  return ` ${today ? 'at' : `on ${at.toLocaleDateString('en', { weekday: 'long' })} at`} ${at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
}

/** A sentence and what can be done about it, for a run that does not go on by itself. */
function problemOf(state: BuildRunState): { text: string; actions: Action[] } | null {
  switch (state.phase) {
    case 'NEEDS_ANSWER':
      return { text: 'One task waits for your answer.', actions: ['decisions'] };
    case 'COST_UNKNOWN':
      return { text: COST_TEXT, actions: ['checked'] };
    case 'PLAN_FAILED':
      return { text: `The ${ARCHITECT}’s model did not give a task list that Deciplain can use, also after being asked again. Small free models often have this problem.`, actions: ['providers', 'again'] };
    case 'NO_MODEL':
      return { text: `The ${ARCHITECT}’s model stopped answering. Finished tasks are kept.`, actions: ['continue', 'providers'] };
    case 'WAITING_PROVIDER':
      return { text: `The AI provider is busy or does not answer right now. Your work is safe, and you do not need to do anything: Deciplain tries again by itself${clockOf(state.next_try_at_epoch)}.`, actions: ['now', 'providers'] };
    case 'WAITING_LIMIT':
      return { text: `Your ${state.tool || 'coding tool'} limit is used up. Nothing is wrong and your work is safe: Deciplain goes on by itself${clockOf(state.next_try_at_epoch)}. To go on sooner, allow another coding tool for this project.`, actions: ['governance'] };
    case 'GAVE_UP':
      return { text: gaveUpText(state), actions: ['tasks', 'continue'] };
    case 'QUALITY_INCOMPLETE':
      return { text: 'The build is saved. The final review found issues that still need work. Write “finish this” to request another correction.', actions: [] };
    case 'QUALITY_UNVERIFIED':
      return { text: 'The build is saved. Deciplain could not verify the finished result. Write “finish this” to request another review.', actions: [] };
    case 'WAITING_INTERNET':
      return { text: 'There is no internet connection right now. Your work is safe, and you do not need to do anything: Deciplain goes on by itself when the internet is back.', actions: [] };
    case 'NOT_RUNNING':
      if (state.reason === 'OWN_ERROR') {
        return { text: 'Deciplain itself made an error and stopped here. It is not your fault, and it was not your computer or your internet. Finished tasks are kept. Continue tries it again. If it stops again, a newer version of Deciplain is needed.', actions: ['continue'] };
      }
      return { text: 'The work was interrupted, for example because the computer was turned off. Finished tasks are kept.', actions: ['continue'] };
    case 'PAUSED':
      return { text: 'You paused the work in this project.', actions: ['continue'] };
    case 'STOPPED':
      return { text: 'The work is stopped. Finished tasks are kept. Continue goes on with the task that was running, from its start. You can also write here first what should be different.', actions: ['continue'] };
    case 'ON_HOLD':
      return { text: 'This project is on hold.', actions: ['governance'] };
    case 'WITHDRAWN':
      return { text: 'This work was taken back before it was finished.', actions: [] };
    default:
      return null;
  }
}

interface Props {
  run: BuildRun;
  messageId: string;
  busy: boolean;
  onOpenProject: (projectId: string) => void;
  onAllow: () => void;
  onTryAgain: () => void;
  onOpen: (target: 'providers' | 'decisions' | 'tasks' | 'governance') => void;
  onWorkChanged: (projectId: string) => void;
}

/** A model that failed is switched off in a project until a person asks for it again. */
export const ModelOffCard: React.FC<{ projectId: string; role: string; busy: boolean; onAnswering: () => void; onOpenProviders?: () => void }> = ({
  projectId, role, busy, onAnswering, onOpenProviders,
}) => {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState('');
  const [openCosts, setOpenCosts] = useState<string[]>([]);
  const ask = async () => {
    setAsking(true);
    setNote('');
    try {
      const r = await orchestratorApi.askModelsAgain(projectId, openCosts);
      setOpenCosts(r.open_costs);
      if (r.answering) onAnswering();
      else if (!r.open_costs.length) setNote('It still does not answer. Try again later, or choose another model.');
    } catch {
      setNote('It could not be asked right now. Try again later, or choose another model.');
    } finally {
      setAsking(false);
    }
  };
  return (
    <div className="build-run" data-testid="model-off">
      <p>{openCosts.length ? COST_TEXT : `The ${role}’s model does not answer right now. Try it again in a few minutes, or choose another model.`}</p>
      <div className="build-run-actions">
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy || asking} onClick={() => void ask()} data-testid="ask-again-btn">
          {asking ? 'Asking…' : openCosts.length ? 'I checked, go on' : 'Try it again'}
        </button>
        {onOpenProviders && <button type="button" className="btn btn-secondary btn-sm" onClick={onOpenProviders}>Choose another model</button>}
      </div>
      {note && <p role="status">{note}</p>}
    </div>
  );
};

/** Under the closing message: a new project's folder is not easy to find by hand. */
/** What was built, in the owner's browser. Deciplain does whatever has to happen before that. */
export const OpenProjectButtons: React.FC<{ projectId: string }> = ({ projectId }) => {
  const [note, setNote] = useState('');
  const [address, setAddress] = useState('');
  const [opening, setOpening] = useState(false);
  const [control, setControl] = useState(false);
  const [starting, setStarting] = useState(false);
  useEffect(() => {
    let on = true;
    orchestratorApi
      .hasControlPage(projectId)
      .then((r) => on && setControl(r.available))
      .catch(() => undefined);
    return () => {
      on = false;
    };
  }, [projectId]);
  const showControl = async () => {
    setNote('');
    setAddress('');
    setStarting(true);
    try {
      const r = await orchestratorApi.openControlPage(projectId);
      setNote(r.kind === 'problem' ? `The control page could not start. ${r.problem ?? ''}` : r.opened ? 'The control page is open in your browser.' : 'The control page is at this address:');
      setAddress(r.url ?? '');
    } catch {
      setNote('The control page could not be opened. Please try again.');
    } finally {
      setStarting(false);
    }
  };
  const show = async () => {
    setNote('');
    setAddress('');
    setOpening(true);
    try {
      const r = await orchestratorApi.openProject(projectId);
      if (r.kind === 'page') {
        setNote(r.opened ? 'Opened in your browser.' : 'It is ready at this address:');
        setAddress(r.url ?? '');
      } else if (r.kind === 'folder') {
        setNote(r.opened ? 'This project has no page to show, so its folder was opened.' : 'This project has no page to show. Its folder is in the message above.');
      } else {
        setNote(`The pages could not be built. ${r.problem ?? ''}`);
      }
    } catch {
      setNote('It could not be opened. Please try again.');
    } finally {
      setOpening(false);
    }
  };
  const open = async () => {
    setNote('');
    try {
      if (!(await orchestratorApi.openProjectFolder(projectId)).opened) setNote('The folder could not be opened from here. Its address is in the message above.');
    } catch {
      setNote('The folder could not be opened from here. Its address is in the message above.');
    }
  };
  return (
    <div className="build-run-actions build-run-folder">
      <button type="button" className="btn btn-primary btn-sm" disabled={opening} onClick={() => void show()} data-testid="open-project-btn">
        {opening ? <LoaderCircle size={13} className="build-run-spin" aria-hidden="true" /> : <ExternalLink size={13} aria-hidden="true" />} {opening ? 'Opening…' : 'Open my project'}
      </button>
      {control && (
        <button type="button" className="btn btn-secondary btn-sm" disabled={starting} onClick={() => void showControl()} data-testid="open-control-btn">
          <SlidersHorizontal size={13} aria-hidden="true" /> {starting ? 'Starting…' : 'Control page'}
        </button>
      )}
      <button type="button" className="btn btn-secondary btn-sm" onClick={() => void open()} data-testid="open-folder-btn">
        <FolderOpen size={13} aria-hidden="true" /> Open the folder
      </button>
      {note && <span className="build-run-quiet break-anywhere" role="status">{note}{address && <> <a href={address} target="_blank" rel="noreferrer">{address}</a></>}</span>}
    </div>
  );
};

export const BuildRunCard: React.FC<Props> = ({ run, messageId, busy, onOpenProject, onAllow, onTryAgain, onOpen, onWorkChanged }) => {
  const [state, setState] = useState<BuildRunState | null>(run.final ?? null);
  const [now, setNow] = useState<BuildLive | null>(null);
  const [error, setError] = useState('');
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [look, setLook] = useState(0);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    if (run.final) setState(run.final);
    if (run.status !== 'STARTED') return undefined;
    let timer = 0;
    let on = true;
    const tick = async () => {
      let ended = false;
      try {
        const r = await orchestratorApi.getBuildRun(run.project_id, messageId);
        ended = r.run.status === 'FINISHED';
        if (on) {
          setState(r.state);
          setNow(r.live ?? null);
        }
      } catch {
        // a missed look is not news; the next one tells
      }
      if (on && !ended) timer = window.setTimeout(() => void tick(), POLL_MS);
    };
    void tick();
    return () => {
      on = false;
      window.clearTimeout(timer);
    };
  }, [run, messageId, look]);

  useEffect(
    () => () => {
      live.current = false;
    },
    []
  );

  const seenPhase = useRef<string | null>(null);
  useEffect(() => {
    if (!state?.phase || state.phase === seenPhase.current) return;
    const first = seenPhase.current === null;
    seenPhase.current = state.phase;
    if (!first) onWorkChanged(run.project_id);
  }, [state?.phase, run.project_id, onWorkChanged]);

  const goOn = async (costsChecked = false) => {
    setStarting(true);
    setError('');
    try {
      if (costsChecked) {
        const { open_costs } = await orchestratorApi.askModelsAgain(run.project_id);
        if (open_costs.length) await orchestratorApi.askModelsAgain(run.project_id, open_costs);
      }
      await stopWaitingWork(run.project_id);
      await orchestratorApi.startProjectWorker(run.project_id, {
        mode: 'live',
        step_up: await orchestratorApi.createSignedStepUpAssertion('worker_start', run.project_id),
      });
    } catch (e) {
      if (live.current) setError((e instanceof Error ? e.message : 'The work could not start.').replace(/^[A-Z][A-Z0-9_]{3,}:\s*/, ''));
    } finally {
      if (live.current) {
        setStarting(false);
        setLook((n) => n + 1);
      }
    }
  };

  const stop = async () => {
    setStopping(true);
    setError('');
    try {
      await orchestratorApi.controlProjectWorker(run.project_id, 'stop');
      // the coding tool ends at once; an answer that a model is writing now is waited for, but not for long here
      for (let i = 0; i < 12 && (await orchestratorApi.getWorker(run.project_id)).service_running; i += 1) await pause(500);
    } catch (e) {
      if (live.current) setError((e instanceof Error ? e.message : 'The work could not be stopped.').replace(/^[A-Z][A-Z0-9_]{3,}:\s*/, ''));
    } finally {
      if (live.current) {
        setStopping(false);
        setLook((n) => n + 1);
        onWorkChanged(run.project_id);
      }
    }
  };

  if (run.status === 'REPLACED') return <p className="build-run-quiet">A newer request took this one’s place.</p>;
  if (run.status === 'MOVED') {
    return (
      <div className="build-run" data-testid="build-run">
        <p>This has a project of its own: <strong>{run.project_label}</strong>. The work goes on there.</p>
        <div className="build-run-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => onOpenProject(run.project_id)}>Open {run.project_label}</button>
        </div>
      </div>
    );
  }
  if (run.status === 'NEEDS_PERMISSION') {
    return (
      <div className="build-run" data-testid="build-run">
        <p>This is your own folder, so Deciplain asks before it changes files here. You allow it once. After that, work starts by itself.</p>
        <div className="build-run-actions">
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={onAllow} data-testid="build-allow-btn">Allow and start</button>
        </div>
      </div>
    );
  }
  if (run.status === 'NOT_STARTED') {
    return (
      <div className="build-run" data-testid="build-run">
        <p>The work could not start. {run.error}</p>
        <div className="build-run-actions">
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={onTryAgain}>Try again</button>
        </div>
      </div>
    );
  }

  const phase = state?.phase ?? 'PLANNING';
  const problem = state ? problemOf(state) : null;
  const planned = (state?.total ?? 0) > 0;
  const finished = phase === 'FINISHED';
  const qualityIssue = phase === 'QUALITY_INCOMPLETE' || phase === 'QUALITY_UNVERIFIED';
  const reviewing = phase === 'LAST_LOOK';
  const step = finished || qualityIssue || reviewing ? 3 : planned ? 2 : 1;
  const reviewLabel = finished ? 'Finished' : qualityIssue ? (phase === 'QUALITY_INCOMPLETE' ? 'Needs work' : 'Review unavailable') : 'Quality review';
  const steps = ['Think it through', 'Make the task list', planned ? `Build and test (${state?.done} of ${state?.total})` : 'Build and test', reviewLabel];
  const tools = (run.tools ?? []).map((t) => TOOL_NAMES[t] ?? t);
  return (
    <div className="build-run" role="status" data-testid="build-run" data-phase={phase}>
      <ol className="build-run-steps">
        {steps.map((label, i) => {
          const mark = i < step || finished ? 'done' : i === step && qualityIssue ? 'issue' : i === step && !problem ? 'now' : 'later';
          return (
            <li key={i} className={`is-${mark}`}>
              {mark === 'done' ? <Check size={14} aria-hidden="true" /> : mark === 'issue' ? <AlertCircle size={14} aria-hidden="true" /> : mark === 'now' ? <LoaderCircle size={14} className="build-run-spin" aria-hidden="true" /> : <Circle size={14} aria-hidden="true" />}
              <span>{label}</span>
            </li>
          );
        })}
      </ol>
      {planned && !finished && (
        <ul className="build-run-tasks">
          {state?.tasks.map((t) => (
            <li key={t.task_id} className={t.status === 'COMPLETED' ? 'is-done' : t.task_id === now?.task_id ? 'is-now' : ''}>
              {t.status === 'COMPLETED' ? <Check size={12} aria-label="Done" /> : t.task_id === now?.task_id ? <LoaderCircle size={12} className="build-run-spin" aria-label="Now" /> : <Circle size={12} aria-label="Not done yet" />}
              <span className="break-anywhere">
                {t.title}
                {t.level && (
                  <span className="build-run-level">
                    {LEVEL_LABEL[t.level]}{t.model ? ` · ${t.tool ? `${t.tool}, ` : ''}AI model: ${t.model}` : ''}{t.level_reason && t.status !== 'COMPLETED' ? ` · ${t.level_reason}` : ''}
                  </span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {!finished && !problem && now && (now.who || now.files_total > 0) && <LiveWork live={now} projectId={run.project_id} messageId={messageId} />}
      {!finished && !problem && (
        <p className="build-run-quiet">
          {phase === 'WAITING_TURN' ? 'Other work in this project comes first. This starts after it.' : phase === 'LAST_LOOK' && state?.next_try_at_epoch ? `Everything is built, but it is not checked as a whole yet: no coding tool could look at it. Deciplain tries again by itself${clockOf(state.next_try_at_epoch)}.` : phase === 'LAST_LOOK' ? 'Now: a last look at the whole result. A coding tool compares it with your request and looks at the pages. If something is missing, the work goes on by itself.' : 'You do not need to do anything. You can close this window; the work goes on.'}
          {tools.length > 0 && ` ${tools.join(' and ')} can write the code, with your account.`}
        </p>
      )}
      {problem && !stopping && (
        <>
          <p>{problem.text}</p>
          {qualityIssue && !!state?.quality_findings?.length && (
            <ul className="build-run-findings">
              {state.quality_findings.map((finding, i) => <li key={i}>{finding}</li>)}
            </ul>
          )}
          {problem.actions.length > 0 && <div className="build-run-actions">
            {problem.actions.map((a) => (
              <button
                key={a}
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={starting || (a === 'again' && busy)}
                onClick={() => (a === 'continue' || a === 'now' || a === 'checked' ? void goOn(a === 'checked') : a === 'again' ? onTryAgain() : onOpen(a))}
              >
                {(a === 'continue' || a === 'now' || a === 'checked') && starting ? 'Starting…' : ACTION_LABEL[a]}
              </button>
            ))}
          </div>}
        </>
      )}
      {run.status === 'STARTED' && (stopping || CAN_STOP.includes(phase)) && (
        <div className="build-run-actions">
          <button type="button" className="btn btn-secondary btn-sm" disabled={stopping} onClick={() => void stop()} title="Stop the work now. Finished tasks are kept, and you can go on later." data-testid="stop-work-btn">
            {stopping ? <LoaderCircle size={13} className="build-run-spin" aria-hidden="true" /> : <Square size={12} aria-hidden="true" />} {stopping ? 'Stopping…' : 'Stop'}
          </button>
        </div>
      )}
      {error && <p className="build-run-error" role="alert">{error}</p>}
    </div>
  );
};
