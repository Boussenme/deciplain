import React, { useEffect, useRef, useState } from 'react';
import { Check, Circle, FolderOpen, LoaderCircle } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { BuildRun, BuildRunState } from '../orchestratorTypes';
import { ARCHITECT } from '../roleNames';
import './BuildRunCard.css';

const TOOL_NAMES: Record<string, string> = { codex: 'Codex', claude_code: 'Claude Code', antigravity: 'Antigravity' };
const POLL_MS = 3000;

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

type Action = 'checked' | 'continue' | 'again' | 'providers' | 'decisions' | 'tasks' | 'governance';
const ACTION_LABEL: Record<Action, string> = {
  checked: 'I checked, go on',
  continue: 'Continue',
  again: 'Try again',
  providers: 'Choose another model',
  decisions: 'Answer',
  tasks: 'See what happened',
  governance: 'Open Project controls',
};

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
    case 'GAVE_UP':
      return { text: 'One task did not pass its checks, also after corrections, so the work stopped safely. Finished tasks are kept.', actions: ['tasks', 'continue'] };
    case 'NOT_RUNNING':
      return { text: 'The work was interrupted, for example because the computer was turned off. Finished tasks are kept.', actions: ['continue'] };
    case 'PAUSED':
    case 'STOPPED':
      return { text: 'You paused the work in this project.', actions: ['continue'] };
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
      <p>{openCosts.length ? COST_TEXT : `The ${role}’s model stopped answering, so it is switched off in this project.`}</p>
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
export const OpenFolderButton: React.FC<{ projectId: string }> = ({ projectId }) => {
  const [note, setNote] = useState('');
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
      <button type="button" className="btn btn-secondary btn-sm" onClick={() => void open()} data-testid="open-folder-btn">
        <FolderOpen size={13} aria-hidden="true" /> Open the folder
      </button>
      {note && <span className="build-run-quiet" role="status">{note}</span>}
    </div>
  );
};

export const BuildRunCard: React.FC<Props> = ({ run, messageId, busy, onOpenProject, onAllow, onTryAgain, onOpen, onWorkChanged }) => {
  const [state, setState] = useState<BuildRunState | null>(run.final ?? null);
  const [error, setError] = useState('');
  const [starting, setStarting] = useState(false);
  const [look, setLook] = useState(0);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    if (run.final) setState(run.final);
    if (run.status !== 'STARTED') return undefined;
    let timer = 0;
    let on = true;
    const tick = async () => {
      try {
        const r = await orchestratorApi.getBuildRun(run.project_id, messageId);
        if (on) setState(r.state);
      } catch {
        // a missed look is not news; the next one tells
      }
      if (on) timer = window.setTimeout(() => void tick(), POLL_MS);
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
  const now = finished ? 3 : planned ? 2 : 1;
  const steps = ['Think it through', 'Make the task list', planned ? `Build and test (${state?.done} of ${state?.total})` : 'Build and test', 'Finished'];
  const tools = (run.tools ?? []).map((t) => TOOL_NAMES[t] ?? t);
  return (
    <div className="build-run" role="status" data-testid="build-run" data-phase={phase}>
      <ol className="build-run-steps">
        {steps.map((label, i) => {
          const mark = i < now || finished ? 'done' : i === now && !problem ? 'now' : 'later';
          return (
            <li key={i} className={`is-${mark}`}>
              {mark === 'done' ? <Check size={14} aria-hidden="true" /> : mark === 'now' ? <LoaderCircle size={14} className="build-run-spin" aria-hidden="true" /> : <Circle size={14} aria-hidden="true" />}
              <span>{label}</span>
            </li>
          );
        })}
      </ol>
      {planned && !finished && (
        <ul className="build-run-tasks">
          {state?.tasks.map((t) => (
            <li key={t.task_id} className={t.status === 'COMPLETED' ? 'is-done' : ''}>
              {t.status === 'COMPLETED' ? <Check size={12} aria-label="Done" /> : <Circle size={12} aria-label="Not done yet" />}
              <span className="break-anywhere">{t.title}</span>
            </li>
          ))}
        </ul>
      )}
      {!finished && !problem && (
        <p className="build-run-quiet">
          {phase === 'WAITING_TURN' ? 'Other work in this project comes first. This starts after it.' : 'You do not need to do anything. You can close this window; the work goes on.'}
          {tools.length > 0 && ` ${tools.join(' and ')} can write the code, with your account.`}
        </p>
      )}
      {problem && (
        <>
          <p>{problem.text}</p>
          <div className="build-run-actions">
            {problem.actions.map((a) => (
              <button
                key={a}
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={starting || (a === 'again' && busy)}
                onClick={() => (a === 'continue' || a === 'checked' ? void goOn(a === 'checked') : a === 'again' ? onTryAgain() : onOpen(a))}
              >
                {(a === 'continue' || a === 'checked') && starting ? 'Starting…' : ACTION_LABEL[a]}
              </button>
            ))}
          </div>
        </>
      )}
      {error && <p className="build-run-error" role="alert">{error}</p>}
    </div>
  );
};
