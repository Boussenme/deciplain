import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Terminal } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import { Plus, TerminalSquare, X } from 'lucide-react';
import { OrchestratorApiError, orchestratorApi } from '../orchestratorApi';
import type { ProjectTerminalSession } from '../orchestratorTypes';
import '@xterm/xterm/css/xterm.css';

type Shell = ProjectTerminalSession & { label: string; io: AbortController };

function terminalTheme() {
  const style = getComputedStyle(document.documentElement);
  const light = document.documentElement.dataset.theme === 'light';
  return {
    background: style.getPropertyValue('--bg-inset').trim(),
    foreground: style.getPropertyValue('--text-primary').trim(),
    cursor: style.getPropertyValue('--text-primary').trim(),
    selectionBackground: '#8495b65e',
    ...(light ? {
      red: '#9d2935', green: '#216c32', yellow: '#715708', blue: '#1b5795',
      magenta: '#753184', cyan: '#1d656b', brightRed: '#b3313c', brightGreen: '#28733a',
      brightYellow: '#735d0e', brightBlue: '#235e99', brightMagenta: '#7c398d', brightCyan: '#256c73',
    } : {}),
  };
}

function ShellView({ projectId, shell, visible }: { projectId: string; shell: Shell; visible: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const fitNow = useRef<() => void>(() => {});
  const focusShell = useRef<() => void>(() => {});
  const firstFocus = useRef(true);
  const [notice, setNotice] = useState('');
  const [inputError, setInputError] = useState('');
  const [exited, setExited] = useState(false);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let alive = true;
    const controller = new AbortController();
    const { signal } = controller;
    const stopIO = () => controller.abort();
    if (shell.io.signal.aborted) return;
    shell.io.signal.addEventListener('abort', stopIO, { once: true });
    let finished = false;
    let readyForFocus = false;
    let offset = 0;
    let timer = 0;
    let resizeTimer = 0;
    let previousSize = '';
    let inputQueue = Promise.resolve();
    const terminal = new Terminal({
      cursorBlink: true,
      fontFamily: 'Deciplain Mono, monospace',
      fontSize: 13,
      scrollback: 5000,
      minimumContrastRatio: 4.5,
      theme: terminalTheme(),
      screenReaderMode: true,
    });
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    terminal.open(element);
    focusShell.current = () => {
      if (!readyForFocus || !firstFocus.current || element.getClientRects().length === 0) return;
      firstFocus.current = false;
      terminal.focus();
    };
    const focusTimer = window.setTimeout(() => {
      readyForFocus = true;
      if (!signal.aborted) focusShell.current();
    }, 800);
    terminal.attachCustomKeyEventHandler(event => {
      if (event.key !== 'Escape' || !event.shiftKey) return true;
      if (event.type === 'keydown') {
        event.preventDefault();
        document.getElementById(`${shell.session_id}-tab`)?.focus();
      }
      return false;
    });

    fitNow.current = () => {
      if (!alive || signal.aborted || element.clientWidth < 20 || element.clientHeight < 20) return;
      fit.fit();
      const size = `${terminal.cols}:${terminal.rows}`;
      if (size === previousSize || finished) return;
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        previousSize = size;
        if (signal.aborted || finished) return;
        void orchestratorApi.resizeProjectTerminal(projectId, shell.session_id, terminal.cols, terminal.rows, signal)
          .catch(() => { previousSize = ''; });
      }, 100);
    };
    const observer = new ResizeObserver(fitNow.current);
    observer.observe(element);
    const themeObserver = new MutationObserver(() => { terminal.options.theme = terminalTheme(); });
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

    const input = terminal.onData((data) => {
      if (finished || signal.aborted) return;
      // Keep input requests in order, including pasted text and control sequences.
      const characters = Array.from(data);
      inputQueue = inputQueue.then(async () => {
        for (let i = 0; alive && !signal.aborted && !finished && i < characters.length; i += 4000) {
          await orchestratorApi.sendProjectTerminalInput(projectId, shell.session_id, characters.slice(i, i + 4000).join(''), signal);
        }
        if (alive) setInputError('');
      }).catch((error: unknown) => {
        if (alive && !signal.aborted) setInputError(`Input could not be sent (${error instanceof Error ? error.message : 'connection lost'}).`);
      });
    });

    const read = async () => {
      if (signal.aborted) return;
      try {
        const result = await orchestratorApi.readProjectTerminal(projectId, shell.session_id, offset, signal);
        if (!alive || signal.aborted) return;
        if (result.truncated) terminal.writeln('\r\n[Earlier terminal output was cleared.]');
        if (result.data) {
          const bytes = Uint8Array.from(atob(result.data), char => char.charCodeAt(0));
          await new Promise<void>(resolve => terminal.write(bytes, resolve));
        }
        if (!alive || signal.aborted) return;
        if (result.data) {
          readyForFocus = true;
          focusShell.current();
        }
        offset = result.next_offset;
        setNotice('');
        if (result.exited) {
          finished = true;
          terminal.options.disableStdin = true;
          setExited(true);
          setNotice(`Process exited${result.exit_code === null ? '.' : ` with code ${result.exit_code}.`}`);
          return;
        }
      } catch (error) {
        if (!alive || signal.aborted) return;
        if (error instanceof OrchestratorApiError && [401, 403, 404, 410].includes(error.status)) {
          finished = true;
          terminal.options.disableStdin = true;
          setExited(true);
          setNotice('This terminal session has ended. Open a new terminal to continue.');
          return;
        }
        setNotice('Connection interrupted. Reconnecting…');
      }
      if (alive) timer = window.setTimeout(() => void read(), document.hidden ? 1000 : 250);
    };
    fitNow.current();
    void read();

    return () => {
      alive = false;
      shell.io.signal.removeEventListener('abort', stopIO);
      stopIO();
      fitNow.current = () => {};
      focusShell.current = () => {};
      window.clearTimeout(timer);
      window.clearTimeout(resizeTimer);
      window.clearTimeout(focusTimer);
      observer.disconnect();
      themeObserver.disconnect();
      input.dispose();
      terminal.dispose();
    };
  }, [projectId, shell.session_id, shell.io]);

  useEffect(() => {
    if (!visible) return;
    fitNow.current();
    focusShell.current();
  }, [visible]);

  return (
    <div className="workspace-shell" hidden={!visible}>
      <div className="workspace-terminal-screen" ref={host} aria-label={`${shell.label}, interactive terminal`} title="Shift+Escape moves focus to the terminal tab" />
      {inputError && <p className="workspace-tool-error" role="alert">{inputError}</p>}
      {notice && <p className="workspace-tool-note" role="status">{notice}</p>}
      {exited && <span className="sr-only">Terminal input is disabled.</span>}
    </div>
  );
}

/** Shells stay mounted when the bottom panel is collapsed or another workspace tab is selected. */
export function ProjectTerminal({ projectId, visible, actions }: { projectId: string; visible: boolean; actions: HTMLDivElement | null }) {
  const [shells, setShells] = useState<Shell[]>([]);
  const [active, setActive] = useState('');
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');
  const [closing, setClosing] = useState<string | null>(null);
  const openSessions = useRef(new Set<string>());
  const alive = useRef(true);
  const nextLabel = useRef(1);
  const openedFirstShell = useRef(false);

  useEffect(() => {
    alive.current = true;
    const sessions = openSessions.current;
    return () => {
      alive.current = false;
      for (const id of sessions) void orchestratorApi.closeProjectTerminal(projectId, id).catch(() => undefined);
      sessions.clear();
    };
  }, [projectId]);

  const openShell = useCallback(async () => {
    openedFirstShell.current = true;
    setStarting(true);
    setError('');
    try {
      const shell = await orchestratorApi.startProjectTerminal(projectId, 80, 24);
      if (!alive.current) {
        void orchestratorApi.closeProjectTerminal(projectId, shell.session_id).catch(() => undefined);
        return;
      }
      openSessions.current.add(shell.session_id);
      const entry = { ...shell, label: `Shell ${nextLabel.current++}`, io: new AbortController() };
      setShells(previous => [...previous, entry]);
      setActive(shell.session_id);
    } catch (reason) {
      if (alive.current) setError(reason instanceof Error ? reason.message : 'Could not open the terminal.');
    } finally {
      if (alive.current) setStarting(false);
    }
  }, [projectId]);

  useEffect(() => {
    if (!visible || openedFirstShell.current) return;
    const frame = requestAnimationFrame(() => {
      if (!openedFirstShell.current) void openShell();
    });
    return () => cancelAnimationFrame(frame);
  }, [visible, openShell]);

  async function closeShell(id: string) {
    shells.find(shell => shell.session_id === id)?.io.abort();
    setClosing(id);
    setError('');
    try {
      await orchestratorApi.closeProjectTerminal(projectId, id);
    } catch (reason) {
      if (!(reason instanceof OrchestratorApiError && [404, 410].includes(reason.status))) {
        setError(reason instanceof Error ? reason.message : 'Could not close the terminal.');
        const io = new AbortController();
        setShells(previous => previous.map(shell => shell.session_id === id ? { ...shell, io } : shell));
        setClosing(null);
        return;
      }
    }
    openSessions.current.delete(id);
    const remaining = shells.filter(shell => shell.session_id !== id);
    setShells(remaining);
    if (active === id) setActive(remaining[remaining.length - 1]?.session_id ?? '');
    setClosing(null);
  }

  return (
    <div className="workspace-terminal" hidden={!visible}>
      {visible && actions && createPortal(
        <button type="button" className="workspace-small-icon" disabled={starting || closing !== null} onClick={() => void openShell()} aria-label="New terminal" title="New terminal">
          <Plus size={16} aria-hidden />
        </button>, actions,
      )}
      {error && <p className="workspace-tool-error" role="alert">{error}</p>}
      {shells.length === 0 ? (
        <div className="workspace-terminal-empty">
          {starting || !openedFirstShell.current ? <p role="status">Opening terminal…</p> : (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void openShell()}>
              <Plus size={14} aria-hidden /> {error ? 'Try again' : 'Start a shell'}
            </button>
          )}
        </div>
      ) : (
        <div className="workspace-terminal-layout">
          <div className="workspace-terminal-output">
            {shells.map(shell => <ShellView key={shell.session_id} projectId={projectId} shell={shell} visible={visible && shell.session_id === active} />)}
          </div>
          <div className="workspace-shell-tabs" aria-label="Open terminal sessions">
            {shells.map(shell => (
              <div className={`workspace-shell-tab${active === shell.session_id ? ' selected' : ''}`} key={shell.session_id}>
                <button id={`${shell.session_id}-tab`} type="button" title={shell.cwd} aria-pressed={active === shell.session_id} onClick={() => setActive(shell.session_id)}><TerminalSquare size={13} aria-hidden /> {shell.label}</button>
                <button type="button" className="workspace-small-icon" disabled={closing !== null || starting} onClick={() => void closeShell(shell.session_id)} aria-label={`Close ${shell.label}`} title={`Close ${shell.label}`}><X size={13} aria-hidden /></button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
