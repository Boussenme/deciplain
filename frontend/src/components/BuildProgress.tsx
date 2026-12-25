import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { WorkerStatusResponse } from '../orchestratorTypes';
import { ARCHITECT } from '../roleNames';

/** What "Build this" just started. knownTasks: tasks that existed before, which say nothing about this request. */
export interface StartedBuild {
  projectId: string;
  knownTasks: string[];
  note: string;
}

type Tone = 'info' | 'success' | 'warn';
interface View {
  tone: Tone;
  text: string;
  final: boolean;
  action?: 'providers' | 'tasks' | 'decisions';
}

const STARTING_GRACE_MS = 20_000;

export function describeBuild(w: WorkerStatusResponse | null, known: string[], ageMs: number): View {
  const working: View = { tone: 'info', text: `The ${ARCHITECT} is making the task list…`, final: false };
  if (!w) return working;
  const tasks = w.tasks_summary
    .map((t) => ({ id: String(t.task_id), status: String(t.status) }))
    .filter((t) => !known.includes(t.id) && t.status !== 'SUPERSEDED');
  const done = tasks.filter((t) => t.status === 'COMPLETED').length;
  const latest = w.latest_worker || {};
  const status = String(latest.status || '');
  const reason = String(latest.idle_reason || '');
  if (tasks.length > 0 && done === tasks.length) {
    return { tone: 'success', text: `Finished. ${done === 1 ? 'The task is' : `All ${done} tasks are`} done and passed the tests. The files are in your project folder.`, final: true, action: 'tasks' };
  }
  if (tasks.some((t) => t.status === 'AWAITING_HUMAN_APPROVAL' || t.status === 'WAITING_FOR_HUMAN')) {
    return { tone: 'warn', text: `${done} of ${tasks.length} tasks done. One task waits for your answer.`, final: false, action: 'decisions' };
  }
  if (tasks.length === 0 && (w.project_status === 'HALTED_ESCALATED' || latest.last_action === 'WORK_ITEM_PLAN_FAILED')) {
    return { tone: 'warn', text: `The ${ARCHITECT}’s model did not give a task list that Deciplain can use, also after being asked again. Small free models often have this problem. Choose another model for the ${ARCHITECT}, then press “Build this” again.`, final: true, action: 'providers' };
  }
  if (w.service_running && status === 'SAFE_STOPPED') {
    return reason === 'SAFE_STOP_NO_QUALIFIED_FALLBACK'
      ? { tone: 'warn', text: `The ${ARCHITECT}’s model stopped answering, so the work waits. Finished tasks are kept. Try again later, or choose another model and press “Build this” again.`, final: false, action: 'providers' }
      : { tone: 'warn', text: `The work stopped safely after ${done} of ${tasks.length} tasks. Open the tasks to see why.`, final: false, action: 'tasks' };
  }
  if (!w.service_running && ageMs > STARTING_GRACE_MS) {
    return { tone: 'warn', text: `Background work is not running. ${done} of ${tasks.length} tasks are done. You can start it again in Project controls.`, final: false, action: 'tasks' };
  }
  if (tasks.length > 0) return { tone: 'info', text: `Building: ${done} of ${tasks.length} tasks done.`, final: false, action: 'tasks' };
  return working;
}

const ACTION_LABEL = { providers: 'Choose another model', tasks: 'See the tasks', decisions: 'Answer' } as const;

interface Props {
  build: StartedBuild;
  onDismiss: () => void;
  onOpen: (target: 'providers' | 'tasks' | 'decisions') => void;
  onFinished: () => void;
}

export const BuildProgress: React.FC<Props> = ({ build, onDismiss, onOpen, onFinished }) => {
  const [worker, setWorker] = useState<WorkerStatusResponse | null>(null);
  const started = useRef(Date.now());
  const finished = useRef(onFinished);
  finished.current = onFinished;

  useEffect(() => {
    let live = true;
    let timer = 0;
    started.current = Date.now();
    setWorker(null);
    const tick = async () => {
      try {
        const w = await orchestratorApi.getWorker(build.projectId);
        if (!live) return;
        setWorker(w);
        if (describeBuild(w, build.knownTasks, Date.now() - started.current).final) {
          finished.current();
          return;
        }
      } catch {
        if (!live) return; // a missed look is not news; the next one tells
      }
      timer = window.setTimeout(() => void tick(), 3000);
    };
    void tick();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [build]);

  const view = describeBuild(worker, build.knownTasks, Date.now() - started.current);
  return (
    <div className={`banner banner-${view.tone}`} role="status" data-testid="build-progress">
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
        <span style={{ flex: '1 1 260px' }}>
          {view.text}
          {!view.final && view.tone === 'info' && ' You can close this window; the work goes on.'}
          {build.note && !view.final && ` ${build.note}`}
        </span>
        {view.action && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => onOpen(view.action as 'providers' | 'tasks' | 'decisions')}>
            {ACTION_LABEL[view.action]}
          </button>
        )}
        <button type="button" className="btn btn-icon" onClick={onDismiss} aria-label="Dismiss notice">
          <X size={13} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
};
