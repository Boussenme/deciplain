import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Hammer } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type { AccountKind, AccountsOverview, BuildSetup } from '../orchestratorTypes';
import { ARCHITECT } from '../roleNames';
import { AccessibleModal } from './AccessibleModal';
import { stopWaitingWork } from './BuildRunCard';
import { NO_TOOLS_NEEDED, readyTools } from './CodingTools';
import './NotionApprovalDialog.css';

// "Build this": everything one plan still needs before work can start, on one screen. Opening it changes nothing. The one
// button below runs the same confirmed steps as Project controls: file access, permission, the request, background work.

const MAX_TEXT = 12_000;
const PLAN_HEADING = `Plan from the ${ARCHITECT}, read and accepted by the owner:`;

/** Server errors read "CODE: sentence"; the owner only needs the sentence. */
const plainError = (err: unknown): string =>
  (err instanceof Error ? err.message : 'Something went wrong. Try again.').replace(/^[A-Z][A-Z0-9_]{3,}:\s*/, '');

type Stage = 'access' | 'permission' | 'request' | 'start';
const STAGE_TEXT: Record<Stage, string> = {
  access: 'Allowing file changes…',
  permission: 'Saving your permission…',
  request: 'Recording what to build…',
  start: 'Starting…',
};

interface Props {
  projectId: string;
  initialText: string;
  planText: string;
  messageId: string;
  onClose: () => void;
  onStarted: () => void;
  onOpenProviders: () => void;
  onOpenAccounts: () => void;
}

export const BuildDialog: React.FC<Props> = ({ projectId, initialText, planText, messageId, onClose, onStarted, onOpenProviders, onOpenAccounts }) => {
  const [setup, setSetup] = useState<BuildSetup | null>(null);
  const [accounts, setAccounts] = useState<AccountsOverview | null>(null);
  const [checkingAccounts, setCheckingAccounts] = useState(true);
  const [text, setText] = useState(initialText);
  const [withPlan, setWithPlan] = useState(true);
  const [chosenAgents, setChosenAgents] = useState<string[] | null>(null);
  const [stage, setStage] = useState<Stage | null>(null);
  const [error, setError] = useState('');
  const open = useRef(true);

  const load = useCallback(async () => {
    try {
      const s = await orchestratorApi.getBuildSetup(projectId);
      if (open.current) setSetup(s);
    } catch (e) {
      if (open.current) setError(plainError(e));
    }
  }, [projectId]);

  useEffect(() => {
    open.current = true;
    void load();
    orchestratorApi.getAccounts().then(
      (a) => { if (open.current) setAccounts(a); },
      () => undefined
    ).finally(() => { if (open.current) setCheckingAccounts(false); });
    return () => {
      open.current = false;
    };
  }, [load]);

  const plan = planText.trim();
  const planFits = plan.length > 0 && text.trim().length + plan.length + PLAN_HEADING.length + 10 <= MAX_TEXT;
  const fullText = planFits && withPlan ? `${text.trim()}\n\n${PLAN_HEADING}\n${plan}` : text.trim();

  const tools = readyTools(accounts);
  const agents = chosenAgents ?? (setup?.permission.mode === 'EXISTING'
    ? setup.permission.external_agents
    : tools.slice(0, 1).map((tool) => tool.kind));
  const toggleAgent = (kind: AccountKind, checked: boolean) => {
    setChosenAgents(checked ? [...agents, kind] : agents.filter((agent) => agent !== kind));
  };
  const contract = setup?.contract ?? null;
  const architectTests = setup !== null && !contract && !setup.folder.has_python_tests;
  const paths = setup ? (contract ? contract.allowed_write_paths : [...setup.folder.suggested_write_paths, ...(architectTests ? [setup.folder.new_tests_dir] : [])]) : [];

  const blocked = !setup
    ? null
    : !setup.models_configured
      ? { text: 'No AI model is connected yet.', action: { label: 'Connect a model', run: onOpenProviders } }
      : setup.permission.mode === 'READ_ONLY'
        ? { text: 'This is Deciplain’s own folder. It always stays read-only. Choose another project to build in.' }
        : setup.on_hold
          ? { text: 'This project is on hold. Release the hold in Project controls first.' }
          : setup.permission.mode === 'PAUSED'
            ? { text: 'You paused AI access for this project. Resume it in Project controls first.' }
            : contract && !contract.valid
              ? { text: 'The file verification_contract.json in this folder cannot be read. Correct it first, or move it out of the folder.' }
              : null;

  const start = async () => {
    if (!setup || blocked || stage || checkingAccounts || !text.trim()) return;
    setError('');
    let recorded = false;
    try {
      let now = setup;
      if (now.read_only_workspace || !now.contract) {
        setStage('access');
        await orchestratorApi.updateWorkspaceAccess(projectId, {
          read_only_workspace: false,
          create_default_contract: !now.contract,
          allowed_write_paths: now.contract ? undefined : now.folder.suggested_write_paths,
          architect_writes_tests: architectTests,
          step_up: await orchestratorApi.createSignedStepUpAssertion('configure_workspace_access', projectId),
        });
        now = await orchestratorApi.getBuildSetup(projectId); // the permission is bound to the rules just created
        if (open.current) setSetup(now);
      }
      // Exactly the tools ticked here: one that was allowed before and is not ticked now is taken out.
      const sameAgents = [...agents].sort().join() === [...now.permission.external_agents].sort().join();
      if (now.permission.mode !== 'EXISTING' || !sameAgents) {
        setStage('permission');
        await orchestratorApi.createProjectPolicy(projectId, {
          approved_actions: now.permission.actions,
          approved_external_agents: agents,
          approval_note: 'Allowed by the owner with Build this',
          step_up: await orchestratorApi.createSignedStepUpAssertion('create_project_execution_policy', projectId),
        });
      }
      setStage('request');
      await stopWaitingWork(projectId);
      await orchestratorApi.requestBuild(projectId, fullText, messageId);
      recorded = true;
      setStage('start');
      await orchestratorApi.startProjectWorker(projectId, {
        mode: 'live',
        external_agent: agents[0] || 'none',
        external_agent_fallback: agents.slice(1),
        auto_handoff: agents.length > 1,
        step_up: await orchestratorApi.createSignedStepUpAssertion('worker_start', projectId),
      });
      onStarted();
      onClose();
    } catch (e) {
      if (!open.current) return;
      setError(recorded ? `What to build is saved, but the work did not start: ${plainError(e)} Press the button again to retry.` : plainError(e));
      await load();
    } finally {
      if (open.current) setStage(null);
    }
  };

  return (
    <AccessibleModal
      open
      title="Build this"
      onClose={() => {
        if (!stage) onClose();
      }}
      footer={
        <>
          <button type="button" className="btn btn-secondary" disabled={stage !== null} onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!setup || blocked !== null || stage !== null || checkingAccounts || !text.trim() || text.trim().length > MAX_TEXT}
            onClick={() => void start()}
            data-testid="build-start-btn"
          >
            <Hammer size={14} aria-hidden="true" />
            <span>{stage ? STAGE_TEXT[stage] : 'Allow and start building'}</span>
          </button>
        </>
      }
    >
      <div className="notion-approval" data-testid="build-dialog">
        {error && (
          <div className="banner banner-danger" role="alert">
            <span>{error}</span>
          </div>
        )}
        <label>
          What to build
          <textarea value={text} rows={4} disabled={stage !== null} onChange={(e) => setText(e.target.value)} />
        </label>
        {plan && (
          <label className="build-check">
            <input type="checkbox" checked={withPlan && planFits} disabled={!planFits || stage !== null} onChange={(e) => setWithPlan(e.target.checked)} />
            <span>{planFits ? `Follow the ${ARCHITECT}’s plan from this chat` : `The ${ARCHITECT}’s plan is too long to add. Describe the main points above.`}</span>
          </label>
        )}

        {!setup && !error && <p className="notion-quiet">Checking the project…</p>}
        {setup && blocked && (
          <div className="banner banner-warn" role="status">
            <span>{blocked.text}</span>
            {blocked.action && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={blocked.action.run}>
                {blocked.action.label}
              </button>
            )}
          </div>
        )}
        {setup && !blocked && (
          <>
            <section>
              <h3>Where files change</h3>
              <p>
                Only <code>{paths.join(', ')}</code> in <code>{setup.workspace_path}</code>.
                {setup.read_only_workspace && ' The folder is read-only now; starting allows these changes.'}
              </p>
            </section>
            <section>
              <h3>How the work is checked</h3>
              {contract ? (
                <p>
                  With the tests already set for this project: <code>{contract.test_commands.join('; ') || 'none'}</code>
                </p>
              ) : architectTests ? (
                <p>
                  Your folder has no Python tests, so the {ARCHITECT} writes them too, in <code>{setup.folder.new_tests_dir}</code>. They catch many
                  mistakes, but tests of your own are a stronger check.
                </p>
              ) : (
                <p>
                  With your own tests in <code>tests/</code>. The {ARCHITECT} cannot change them.
                </p>
              )}
              {!contract && paths.includes('web/') && (
                <p className="notion-quiet">A website may use ready-made packages from the internet. It is built after every step.</p>
              )}
              {setup.folder.has_javascript_project && (
                <p className="notion-quiet">Deciplain runs Python tests only. JavaScript tests of this project are not run.</p>
              )}
            </section>
            <section>
              <h3>Who writes the code</h3>
              {checkingAccounts ? (
                <p role="status">Checking coding accounts…</p>
              ) : tools.length > 0 || agents.length > 0 ? (
                <>
                  {agents.filter((agent) => !tools.some((tool) => tool.kind === agent)).map((agent) => (
                    <label key={agent} className="build-check">
                      <input
                        type="checkbox"
                        checked
                        disabled={stage !== null}
                        onChange={() => setChosenAgents(agents.filter((k) => k !== agent))}
                      />
                      <span>{accounts?.kinds.find((tool) => tool.kind === agent)?.display_name || agent}, already allowed for this project</span>
                    </label>
                  ))}
                  {tools.map((t) => (
                    <label key={t.kind} className="build-check">
                      <input
                        type="checkbox"
                        checked={agents.includes(t.kind)}
                        disabled={stage !== null}
                        onChange={(e) => toggleAgent(t.kind, e.target.checked)}
                      />
                      <span>{t.display_name}, with your account</span>
                    </label>
                  ))}
                  {agents.length === 1 && tools.length > 1 && <p className="notion-quiet">Select another tool if you want Deciplain to have a fallback.</p>}
                  {agents.length === 0 && <p>The {ARCHITECT} writes the code itself.</p>}
                </>
              ) : (
                <p>
                  The {ARCHITECT}, with the model you chose. {accounts?.agents_unavailable_here ? '' : 'Codex, Claude Code or Antigravity can help, but you do not need them. '}
                  {accounts && !accounts.agents_unavailable_here && (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={onOpenAccounts} title={NO_TOOLS_NEEDED}>
                      Connected accounts
                    </button>
                  )}
                </p>
              )}
            </section>
            <p className="notion-quiet">
              Work continues in the background. Your selected model and coding accounts may incur provider charges.
            </p>
          </>
        )}
      </div>
    </AccessibleModal>
  );
};
