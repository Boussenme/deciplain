import React, { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, Check, Cloud, Cpu, ExternalLink, FolderOpen, PlayCircle, Plug, Server, Settings2, Sparkles } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';
import type {
  AccountsOverview,
  DiscoveredModel,
  IntelligenceProvider,
  IntelligenceSettings,
  ProviderPreset,
} from '../orchestratorTypes';
import { DeciplainMark, Orb } from './Identity';
import { readyTools } from './CodingTools';
import { DemoWalkthrough } from './DemoWalkthrough';
import { ModelFilter } from './ModelFilter';
import './FirstRunGuide.css';
import { filterModels, hasFreeModels, isFreePrice, modelLabel, priceSentence } from '../modelPricing';
import { ARCHITECT, GUIDE } from '../roleNames';
import { LOCAL_PRESETS, ONLINE_HINT, ONLINE_PRESETS, PRESET_HELP } from '../providerCatalog';

// First-run setup assigns only missing roles. Discovering models does not test inference.

export const FIRST_RUN_GUIDE_KEY = 'deciplain.firstRunGuide';

type Step = 'welcome' | 'source' | 'connect' | 'models' | 'ready' | 'later' | 'demo';
type Source = 'local' | 'online' | 'custom' | 'existing';
type Target = 'both' | 'luna' | 'sol';

function portOf(url: string): string {
  try {
    const u = new URL(url);
    return u.port || (u.protocol === 'https:' ? '443' : '80');
  } catch {
    return '';
  }
}

const ExternalA: React.FC<{ href: string; children: React.ReactNode }> = ({ href, children }) => (
  <a className="frg-link" href={href} target="_blank" rel="noopener noreferrer">
    {children} <ExternalLink size={11} aria-hidden="true" />
  </a>
);

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

function costLabel(provider: IntelligenceProvider | undefined, m: DiscoveredModel | undefined): string {
  if (provider?.billing === 'none') return 'Free · runs on your computer';
  return priceSentence(m?.pricing) || 'Cost not stated by the provider';
}

interface FirstRunGuideProps {
  open: boolean;
  onClose: (completed: boolean) => void;
  onCreateProject: () => void;
  onOpenFolder: () => void;
  onOpenAccounts: () => void;
  resumeAfterSignIn?: boolean;
  onOpenProviders: () => void;
}

export const FirstRunGuide: React.FC<FirstRunGuideProps> = ({
  open,
  onClose,
  onCreateProject,
  onOpenFolder,
  onOpenAccounts,
  resumeAfterSignIn = false,
  onOpenProviders,
}) => {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const headingRef = useRef<HTMLHeadingElement | null>(null);

  const [settings, setSettings] = useState<IntelligenceSettings | null>(null);
  const [step, setStep] = useState<Step>('welcome');
  const [source, setSource] = useState<Source>('online');
  const [preset, setPreset] = useState<string>('openrouter');
  const [baseUrl, setBaseUrl] = useState<string | null>(null); // null: use the preset's address
  const [apiKey, setApiKey] = useState('');
  const [customLabel, setCustomLabel] = useState('');
  const [customAdapter, setCustomAdapter] = useState<'openai_chat' | 'anthropic_messages'>('openai_chat');
  const [existingId, setExistingId] = useState('');
  const [providerId, setProviderId] = useState<string | null>(null);
  // The provider this guide saved during this visit, so a retry at a corrected address updates it instead of adding another.
  const [draft, setDraft] = useState<{ id: string; preset: string } | null>(null);
  const [models, setModels] = useState<DiscoveredModel[]>([]);
  const [listUnavailable, setListUnavailable] = useState(false);
  // The provider was saved but did not list models: the model ID can be typed from its documentation instead.
  const [canTypeModel, setCanTypeModel] = useState(false);
  // The address a key was saved for during this visit; the key field empties once the keyring holds it.
  const [keySavedFor, setKeySavedFor] = useState<string | null>(null);
  const [sameModel, setSameModel] = useState(true);
  const [replaceKey, setReplaceKey] = useState(false);
  const [target, setTarget] = useState<Target>('both');
  const [demoFrom, setDemoFrom] = useState<Step>('welcome');
  const [lunaModel, setLunaModel] = useState('');
  const [solModel, setSolModel] = useState('');
  const [filter, setFilter] = useState('');
  const [freeOnly, setFreeOnly] = useState(false);
  const [serviceFilter, setServiceFilter] = useState('');
  // Which part of a check is running, and whether it has taken long enough to say so.
  const [phase, setPhase] = useState<'saving' | 'listing' | null>(null);
  const [slow, setSlow] = useState(false);
  const checkRun = useRef(0); // a check that was stopped, or replaced by a newer one, must not change the screen
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<AccountsOverview | null>(null);
  const [accountsProblem, setAccountsProblem] = useState(false);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!open || !dialog) return;
    const previous = document.activeElement;
    if (!dialog.open) dialog.showModal();
    return () => {
      dialog.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const run = ++checkRun.current;
    setSettings(null);
    setAccounts(null);
    setProblem(null);
    setPhase(null);
    setBusy(null);
    setServiceFilter('');
    setStep('welcome');
    setTarget('both');
    setSource('online');
    setPreset('openrouter');
    setSameModel(true);
    setBaseUrl(null);
    setApiKey('');
    setReplaceKey(false);
    setProviderId(null);
    setDraft(null);
    setKeySavedFor(null);
    orchestratorApi
      .getIntelligenceSettings()
      .then((s) => {
        if (run !== checkRun.current) return;
        setSettings(s);
        if (s.roles.luna.configured && !s.roles.sol.configured) setTarget('sol');
        if (!s.roles.luna.configured && s.roles.sol.configured) setTarget('luna');
        if (s.providers.length > 0) {
          setExistingId(s.providers[0].id);
          setSource('existing');
        }
        if (resumeAfterSignIn && s.roles.luna.configured && s.roles.sol.configured) setStep('ready');
      })
      .catch((err) => {
        if (run === checkRun.current) setProblem(errorText(err, 'Could not read the provider settings.'));
      });
    return () => { checkRun.current += 1; };
  }, [open, resumeAfterSignIn]);

  useEffect(() => {
    headingRef.current?.focus({ preventScroll: true });
    setProblem(null);
  }, [step]);

  useEffect(() => {
    setSlow(false);
    if (!phase) return;
    const timer = window.setTimeout(() => setSlow(true), 6000);
    return () => window.clearTimeout(timer);
  }, [phase]);

  const loadAccounts = () => {
    setAccountsProblem(false);
    orchestratorApi.getAccounts().then(setAccounts, () => setAccountsProblem(true));
  };

  useEffect(() => {
    if (open && step === 'ready') loadAccounts();
  }, [open, step]);

  const presets = useMemo(() => {
    const m: Record<string, ProviderPreset> = {};
    (settings?.presets || []).forEach((p) => {
      m[p.preset] = p;
    });
    return m;
  }, [settings]);

  const provider = useMemo(
    () => (settings?.providers || []).find((p) => p.id === providerId),
    [settings, providerId]
  );

  if (!open) return null;

  const chosenPreset = presets[preset];
  const shownUrl = baseUrl ?? chosenPreset?.base_url ?? '';

  const pickSource = (s: Source) => {
    setSource(s);
    setCanTypeModel(false);
    if (s === 'local') setPreset('ollama');
    if (s === 'online') setPreset('openrouter');
    if (s === 'custom') setPreset('custom_openai');
    setBaseUrl(s === 'custom' ? '' : null);
    setApiKey('');
    setReplaceKey(false);
    setKeySavedFor(null);
  };

  const listModels = async (pid: string, fresh: IntelligenceSettings, run: number) => {
    const res = await orchestratorApi.discoverModels(pid);
    if (run !== checkRun.current) return;
    const prov = fresh.providers.find((p) => p.id === pid);
    if (!res.ok || !res.models?.length) {
      const reason = res.error || res.note || 'The provider did not return a model list.';
      if (prov?.local || prov?.billing === 'none') {
        throw new Error(
          `Nothing answered at ${prov.base_url}. Start ${prov.label.replace(/ \(this computer\)$/, '')} and load a model, then check again.`
        );
      }
      if (res.supported === false) {
        setModels([]);
        setListUnavailable(true);
        setStep('models');
        return;
      }
      if (res.http_status === 401 || res.http_status === 403 || (res.http_status === 400 && /api.?key/i.test(res.error || ''))) {
        throw new Error(`${prov?.label || 'The provider'} refused the key (HTTP ${res.http_status}). Check the key and try again.`);
      }
      setCanTypeModel(true);
      const why = res.http_status ? `HTTP ${res.http_status}` : String(reason).slice(0, 160);
      throw new Error(`${prov?.label || 'The provider'} did not list its models (${why}).`);
    }
    const sorted = [...res.models].sort((a, b) => Number(isFreePrice(b.pricing)) - Number(isFreePrice(a.pricing)));
    setModels(sorted);
    setListUnavailable(false);
    setLunaModel('');
    setSolModel('');
    setFilter('');
    setFreeOnly(hasFreeModels(sorted, prov));
    setStep('models');
  };

  const typeModelInstead = () => {
    setModels([]);
    setListUnavailable(true);
    setLunaModel('');
    setSolModel('');
    setCanTypeModel(false);
    setStep('models');
  };

  const connect = async () => {
    const run = ++checkRun.current;
    setBusy('connect');
    setProblem(null);
    setCanTypeModel(false);
    setLunaModel('');
    setSolModel('');
    try {
      let fresh = settings as IntelligenceSettings;
      let pid: string;
      if (source === 'existing') {
        pid = existingId;
      } else {
        const p = presets[preset];
        const url = (baseUrl ?? p?.base_url ?? '').trim();
        if (!url) throw new Error('Enter the address of the service.');
        const adapter = source === 'custom' ? customAdapter : p?.adapter || 'openai_chat';
        const keyNeeded = source === 'online' || (source === 'custom' && apiKey.trim() !== '');
        // Reuse a provider already saved for this address instead of adding a duplicate.
        const same = fresh.providers.find((x) => x.base_url.replace(/\/+$/, '') === url.replace(/\/+$/, '') && x.adapter === adapter);
        if (source === 'online' && !apiKey.trim() && !same) throw new Error('Paste the API key from your account with this service.');
        if (source === 'custom' && !customLabel.trim()) throw new Error("Enter the provider's name, so you can recognise it later.");
        const label = source === 'custom' ? customLabel.trim() : p?.label || 'Provider';
        const presetKey = source === 'custom' ? (customAdapter === 'anthropic_messages' ? 'custom_anthropic' : 'custom_openai') : preset;
        const target = same || (draft && draft.preset === presetKey ? fresh.providers.find((x) => x.id === draft.id) : undefined);
        if (same && !apiKey.trim()) {
          pid = same.id;
        } else {
          setPhase('saving');
          const res = await orchestratorApi.saveProvider({
            provider_id: target ? target.id : null,
            label: target && target === same ? same.label : label,
            adapter,
            base_url: url,
            credential_source: keyNeeded ? 'keyring' : 'none',
            env_var: null,
            api_key: keyNeeded ? apiKey.trim() : null,
            billing: source === 'local' ? 'none' : 'provider',
            options: adapter === 'openai_chat' ? { ...(p?.options || {}) } : {},
            preset: presetKey,
            confirm_env_key_for_address: false,
          });
          fresh = res.settings;
          pid = res.provider_id;
          if (run !== checkRun.current) return;
          if (!same) setDraft({ id: pid, preset: presetKey });
          setKeySavedFor(keyNeeded ? url : null);
          setReplaceKey(false);
          setApiKey('');
        }
      }
      setSettings(fresh);
      setProviderId(pid);
      setPhase('listing');
      await listModels(pid, fresh, run);
    } catch (err) {
      if (run === checkRun.current) setProblem(errorText(err, 'That did not work.'));
    } finally {
      if (run === checkRun.current) {
        setBusy(null);
        setPhase(null);
      }
    }
  };

  const stopChecking = () => {
    checkRun.current += 1;
    setBusy(null);
    setPhase(null);
    setProblem('Stopped. Nothing was sent to a model. You can check again at any time.');
  };

  const visibleModels = filterModels(models, freeOnly, filter);
  const allRolesConfigured = Boolean(settings?.roles.luna.configured && settings?.roles.sol.configured);
  const availableTools = readyTools(accounts);
  const roleName = target === 'luna' ? GUIDE : ARCHITECT;
  // The first picker holds the shared model or the only role that still needs one.
  const pickedModel = lunaModel.trim();
  const pickedArchitect = sameModel ? pickedModel : solModel.trim();
  const canSave = Boolean(pickedModel && (target !== 'both' || pickedArchitect));

  const payload = (id: string) => {
    const m = models.find((x) => x.model_id === id);
    return { model_id: id, display_name: m?.display_name || null, pricing: m?.pricing || null };
  };

  const assign = async () => {
    if (!providerId || !canSave) return;
    setBusy('assign');
    setProblem(null);
    try {
      const selection = target === 'both'
        ? { luna: payload(pickedModel), sol: payload(pickedArchitect) }
        : { [target]: payload(pickedModel) };
      const res = await orchestratorApi.configureInitialRoles(providerId, selection);
      setSettings(res.settings);
      setStep('ready');
    } catch (err) {
      setProblem(errorText(err, 'The model setup could not be saved.'));
    } finally {
      setBusy(null);
    }
  };

  const showDemo = () => {
    setDemoFrom(step);
    setStep('demo');
  };

  const finish = (then?: () => void) => {
    onClose(true);
    if (then) then();
  };

  const stepIndex = { welcome: 0, source: 1, connect: 2, models: 3, ready: 4, later: 0, demo: 0 }[step];
  const back: Partial<Record<Step, Step>> = {
    source: 'welcome',
    connect: 'source',
    models: 'connect',
    later: 'welcome',
    demo: demoFrom,
  };
  const help = source === 'online' || source === 'local' ? PRESET_HELP[preset] : undefined;
  const portClash =
    source === 'local' && portOf(shownUrl) !== '' && portOf(shownUrl) === (window.location.port || (window.location.protocol === 'https:' ? '443' : '80'));

  const shownServices = ONLINE_PRESETS.filter(
    (id) => presets[id] && `${presets[id].label} ${ONLINE_HINT[id]}`.toLowerCase().includes(serviceFilter.trim().toLowerCase())
  );
  const serviceName =
    source === 'existing'
      ? settings?.providers.find((p) => p.id === existingId)?.label || 'the provider'
      : source === 'custom'
      ? customLabel.trim() || 'the provider'
      : (chosenPreset?.label || 'the provider').replace(/ \(this computer\)$/, '');
  // Saved during this visit, or earlier for a provider at exactly this address.
  const savedEarlier = (settings?.providers || []).some(
    (p) =>
      source === 'online' &&
      p.adapter === chosenPreset?.adapter &&
      p.base_url.replace(/\/+$/, '') === shownUrl.trim().replace(/\/+$/, '') &&
      settings?.credentials[p.id]?.status === 'keyring' &&
      settings.credentials[p.id].usable
  );
  const keyIsSaved = !replaceKey && !apiKey && (savedEarlier || Boolean(keySavedFor && keySavedFor === shownUrl.trim()));

  const renderModelPicker = (
    id: string,
    value: string,
    onChange: (v: string) => void,
    role: 'luna' | 'sol' | 'both'
  ) => {
    const name = role === 'luna' ? GUIDE : role === 'sol' ? ARCHITECT : `${GUIDE} and ${ARCHITECT}`;
    const picked = models.find((m) => m.model_id === value);
    return (
      <div className="frg-picker" role="group" aria-label={name}>
        <div className="frg-picker-head">
          {role !== 'sol' && <Orb kind="luna" size={30} />}
          {role !== 'luna' && <Orb kind="sol" size={30} />}
          <span>
            <strong>{name}</strong>
            <small>
              {role === 'luna' ? 'Talks with you. A fast model suits it.' : role === 'sol' ? 'Plans and reviews. A capable model suits it.' : 'One model for both roles.'}
            </small>
          </span>
        </div>
        {listUnavailable ? (
            <input
              id={id}
              type="text"
              aria-label={`Model for the ${name}`}
              value={value}
              disabled={busy !== null}
              maxLength={200}
              placeholder="Model identifier, exactly as the provider names it"
              onChange={(e) => onChange(e.target.value)}
            />
          ) : (
            <select
              id={id}
              aria-label={`Model for the ${name}`}
              size={Math.min(role === 'both' || target !== 'both' ? 8 : 5, Math.max(3, visibleModels.length))}
              value={value}
              disabled={busy !== null}
              onChange={(e) => onChange(e.target.value)}
            >
              {!value && <option value="" disabled>Select a model</option>}
              {/* A chosen model that the filter hides stays in the list, so the choice never looks lost. */}
              {picked && !visibleModels.includes(picked) && <option value={picked.model_id}>{modelLabel(picked, provider)}</option>}
              {visibleModels.length === 0 && !picked && <option disabled>No model matches your search</option>}
              {visibleModels.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {modelLabel(m, provider)}
                </option>
              ))}
            </select>
          )}
        {value && <small className="frg-cost">{picked?.display_name || value} · {costLabel(provider, picked)}</small>}
      </div>
    );
  };

  return (
    <dialog
      ref={dialogRef}
      className="frg-dialog"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onClose(false);
      }}
    >
      <div className="frg-card">
        <div className="frg-top">
          {back[step] ? (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setStep(back[step] as Step)} disabled={busy !== null}>
              <ArrowLeft size={14} aria-hidden="true" /> Back
            </button>
          ) : (
            <span />
          )}
          {stepIndex > 0 ? (
            <ol className="frg-steps" aria-label={`Step ${stepIndex} of 4`}>
              {[1, 2, 3, 4].map((n) => (
                <li key={n} className={n < stepIndex ? 'done' : n === stepIndex ? 'current' : ''} aria-hidden="true" />
              ))}
            </ol>
          ) : (
            <span />
          )}
          {step !== 'ready' && step !== 'later' && step !== 'demo' ? (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setStep('later')} disabled={busy !== null}>
              Skip for now
            </button>
          ) : (
            <span />
          )}
        </div>

        {step === 'welcome' && (
          <section className="frg-body frg-welcome">
            <DeciplainMark size={48} />
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              Set up your first build
            </h2>
            <p className="frg-lead">
              {allRolesConfigured
                ? 'Your models are configured. Continue to open a folder or start a new project.'
                : `Choose one model for chat and planning. Then you can connect a coding agent such as Claude Code or Codex.`}
            </p>
            {problem && <p className="frg-problem" role="alert">{problem}</p>}
            <div className="frg-actions">
              <button type="button" className="btn btn-secondary" onClick={showDemo}>
                <PlayCircle size={15} aria-hidden="true" /> See a demonstration
              </button>
              <button type="button" className="btn btn-primary" disabled={!settings} onClick={() => setStep(allRolesConfigured ? 'ready' : 'source')}>
                {allRolesConfigured ? 'Continue to projects' : 'Connect a model'}
              </button>
            </div>
            <p className="frg-foot">The recorded demonstration needs no account.</p>
          </section>
        )}

        {step === 'source' && (
          <section className="frg-body">
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              {target === 'both' ? 'Choose a provider' : `Choose a provider for the ${roleName}`}
            </h2>
            {target !== 'both' && <p className="frg-lead">Set up the {roleName}. Your other role is already configured.</p>}
            <div className="frg-options" role="radiogroup" aria-label="Provider type">
              <button type="button" role="radio" aria-checked={source === 'online'} className="frg-option" onClick={() => pickSource('online')}>
                <Cloud size={18} aria-hidden="true" />
                <span>
                  <strong>Popular online provider</strong>
                  <small>OpenRouter, OpenAI, Anthropic, Google Gemini, Mistral, DeepSeek, Groq and more: paste an API key from your account.</small>
                </span>
              </button>
              <button type="button" role="radio" aria-checked={source === 'custom'} className="frg-option" onClick={() => pickSource('custom')}>
                <Server size={18} aria-hidden="true" />
                <span>
                  <strong>Custom API provider</strong>
                  <small>Any other online service with an OpenAI- or Anthropic-compatible API, including third-party gateways and free providers.</small>
                </span>
              </button>
              <button type="button" role="radio" aria-checked={source === 'local'} className="frg-option" onClick={() => pickSource('local')}>
                <Cpu size={18} aria-hidden="true" />
                <span>
                  <strong>Local models</strong>
                  <small>Run models on this computer with Ollama, LM Studio, llama.cpp or vLLM. Optional; free and private.</small>
                </span>
              </button>
              {(settings?.providers.length || 0) > 0 && (
                <button type="button" role="radio" aria-checked={source === 'existing'} className="frg-option" onClick={() => pickSource('existing')}>
                  <Plug size={18} aria-hidden="true" />
                  <span>
                    <strong>Previously connected provider</strong>
                    <small>{settings?.providers.map((p) => p.label).join(', ')}</small>
                  </span>
                </button>
              )}
            </div>
            <p className="frg-foot">
              Your provider decides usage and cost. Deciplain sets no limits, never switches you from a free model to a paid one,
              and checking for models sends no message.
            </p>
            <div className="frg-actions">
              <button type="button" className="btn btn-primary" onClick={() => setStep('connect')} disabled={!settings}>
                Continue
              </button>
            </div>
          </section>
        )}

        {step === 'connect' && (
          <section className="frg-body">
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              {source === 'local'
                ? 'Which program runs your models?'
                : source === 'online'
                ? 'Connect an online service'
                : source === 'custom'
                ? 'Connect a custom API provider'
                : 'Use a previously connected provider'}
            </h2>
            <form
              className="frg-form"
              onSubmit={(e) => {
                e.preventDefault();
                void connect();
              }}
            >
              {source === 'existing' && (
                <div className="frg-options" role="radiogroup" aria-label="Saved providers">
                  {settings?.providers.map((p) => (
                    <button key={p.id} type="button" role="radio" aria-checked={existingId === p.id} className="frg-option compact" onClick={() => setExistingId(p.id)}>
                      <span>
                        <strong>{p.label}</strong>
                        <small>{p.base_url}</small>
                      </span>
                    </button>
                  ))}
                </div>
              )}

              <fieldset className="frg-fields" disabled={busy !== null}>
              {source === 'online' && (
                <input
                  type="search"
                  aria-label="Find a service"
                  placeholder="Find a service"
                  value={serviceFilter}
                  onChange={(e) => setServiceFilter(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') e.preventDefault(); // searching must not start a check
                  }}
                />
              )}
              {source === 'online' && shownServices.length === 0 && (
                <p className="frg-foot">Not in this list. Go back and choose "Custom API provider" to add it by its address.</p>
              )}
              {(source === 'local' || source === 'online') && (
                <div className={source === 'online' ? 'frg-options two services' : 'frg-options'} role="radiogroup" aria-label="Program or service">
                  {(source === 'local' ? LOCAL_PRESETS.filter((id) => presets[id]) : shownServices)
                    .map((id) => (
                      <button
                        key={id}
                        type="button"
                        role="radio"
                        aria-checked={preset === id}
                        className="frg-option compact"
                        onClick={() => {
                          setPreset(id);
                          setBaseUrl(null);
                          setReplaceKey(false);
                          setApiKey(''); // a key typed for one service is never offered to another
                          setProblem(null);
                          setCanTypeModel(false);
                        }}
                      >
                        <span>
                          <strong>{presets[id].label.replace(/ \(this computer\)$/, '')}</strong>
                          <small>{source === 'local' ? presets[id].base_url : ONLINE_HINT[id]}</small>
                        </span>
                      </button>
                    ))}
                </div>
              )}

              {help && (
                <p className="frg-help">
                  {help.text} <ExternalA href={help.link}>{help.linkText}</ExternalA>
                  {help.extra && (
                    <>
                      {' · '}
                      <ExternalA href={help.extra.link}>{help.extra.linkText}</ExternalA>
                    </>
                  )}
                </p>
              )}

              {source === 'custom' && (
                <>
                  <p className="frg-help">
                    Any online service with an OpenAI- or Anthropic-compatible API: third-party gateways, free providers, hosted
                    open models. You don't need to run anything yourself; the details are in the provider's API documentation.
                  </p>
                  <label htmlFor="frg-label">Provider name</label>
                  <input id="frg-label" type="text" value={customLabel} maxLength={80} placeholder="For example: Example Gateway" onChange={(e) => setCustomLabel(e.target.value)} />
                  <label htmlFor="frg-adapter">API format</label>
                  <select id="frg-adapter" value={customAdapter} onChange={(e) => setCustomAdapter(e.target.value as 'openai_chat' | 'anthropic_messages')}>
                    <option value="openai_chat">OpenAI-compatible (Chat Completions): most providers</option>
                    <option value="anthropic_messages">Anthropic-compatible (Messages)</option>
                  </select>
                </>
              )}

              {(source === 'local' || source === 'custom') && (
                <>
                  <label htmlFor="frg-url">{source === 'custom' ? 'Base URL' : 'Address'}</label>
                  <input
                    id="frg-url"
                    type="url"
                    value={shownUrl}
                    maxLength={300}
                    placeholder="https://api.example.com/v1"
                    onChange={(e) => setBaseUrl(e.target.value)}
                  />
                  {source === 'custom' && (
                    <small className="frg-note">The API address from the provider's documentation, often ending in /v1.</small>
                  )}
                  {portClash && (
                    <small className="frg-note">
                      Deciplain itself uses port {portOf(shownUrl)}. Start this program on another port (for example with
                      &quot;--port 8001&quot;) and enter that address.
                    </small>
                  )}
                </>
              )}

              {(source === 'online' || source === 'custom') && (
                <>
                  <label htmlFor="frg-key">{source === 'online' ? `${serviceName} API key` : 'API key (optional)'}</label>
                  {keyIsSaved ? (
                    <div className="frg-key-saved" id="frg-key">
                      <Check size={15} aria-hidden="true" /> <span>Key saved for {serviceName}</span>
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReplaceKey(true)}>
                        Use another key
                      </button>
                    </div>
                  ) : (
                    <input
                      id="frg-key"
                      type="password"
                      autoComplete="off"
                      spellCheck={false}
                      value={apiKey}
                      maxLength={4096}
                      onChange={(e) => setApiKey(e.target.value)}
                    />
                  )}
                  <small className="frg-note">
                    {keyIsSaved
                      ? 'It is in your system keyring. A different address needs the key again.'
                      : `${source === 'custom' ? 'Leave empty only if this provider needs no key. ' : ''}Saved in your system keyring and only sent to this address. Deciplain never shows it again.`}
                  </small>
                </>
              )}
              </fieldset>

              {phase && (
                <div className="frg-progress" role="status">
                  <span className="frg-spinner" aria-hidden="true" />
                  <span>
                    <strong>{phase === 'saving' ? (source === 'local' ? 'Saving the address…' : 'Saving the key in your system keyring…') : `Asking ${serviceName} for its models…`}</strong>
                    <small>
                      {slow
                        ? 'This is taking longer than usual. A slow connection or a busy service can cause it.'
                        : 'This only reads the list of models. No message is sent.'}
                    </small>
                  </span>
                  {phase === 'listing' && (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={stopChecking}>
                      Stop
                    </button>
                  )}
                </div>
              )}
              {problem && (
                <p className="frg-problem" role="alert">
                  {problem}
                </p>
              )}
              <div className="frg-actions">
                {canTypeModel && providerId && (
                  <button type="button" className="btn btn-secondary" onClick={typeModelInstead} disabled={busy !== null}>
                    Enter a model ID instead
                  </button>
                )}
                <button type="submit" className="btn btn-primary" disabled={busy !== null || (source === 'existing' && !existingId)}>
                  {busy === 'connect' ? 'Checking…' : 'Check for models'}
                </button>
              </div>
            </form>
          </section>
        )}

        {step === 'models' && (
          <section className="frg-body">
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              {target === 'both' ? (sameModel ? 'Choose a model' : 'Choose a model for each role') : `Choose the ${roleName}’s model`}
            </h2>
            <p className="frg-lead">
              {listUnavailable
                ? `${provider?.label || 'This provider'} did not list its models. Type the model ID exactly as the provider's documentation names it.`
                : `${models.length} model${models.length === 1 ? '' : 's'} available from ${provider?.label || 'the provider'}.`}
            </p>
            {!listUnavailable && (models.length > 8 || hasFreeModels(models, provider)) && (
              <div className="frg-filter">
                <ModelFilter models={models} provider={provider} freeOnly={freeOnly} onFreeOnly={setFreeOnly} text={filter} onText={setFilter} />
              </div>
            )}
            <div className="frg-pickers">
              {renderModelPicker('frg-model', lunaModel, setLunaModel, target === 'both' && !sameModel ? 'luna' : target)}
              {target === 'both' && !sameModel && renderModelPicker('frg-sol', solModel, setSolModel, 'sol')}
            </div>
            {target === 'both' && (
              <details className="frg-advanced">
                <summary>Separate models for each role</summary>
                <label className="frg-check">
                  <input type="checkbox" checked={!sameModel} disabled={busy !== null} onChange={(e) => setSameModel(!e.target.checked)} />
                  Choose a model for the {GUIDE} and a model for the {ARCHITECT}
                </label>
                <p className="frg-foot">You can use a different provider for each role in Settings → AI providers.</p>
              </details>
            )}
            {problem && (
              <p className="frg-problem" role="alert">
                {problem}
              </p>
            )}
            <div className="frg-actions sticky">
              <button type="button" className="btn btn-primary" onClick={() => void assign()} disabled={busy !== null || !canSave}>
                {busy === 'assign' ? 'Saving…' : target === 'both' && !sameModel ? 'Use these models' : 'Use this model'}
              </button>
            </div>
          </section>
        )}

        {step === 'ready' && (
          <section className="frg-body">
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              Open a project
            </h2>
            <p className="frg-lead">Open an existing folder or start a project. Then describe what you want built in the chat.</p>
            <p className="frg-foot">Model settings are saved. Listing models sends no message, so your first conversation is the first real test.</p>
            <div className="frg-actions">
              <button type="button" className="btn btn-secondary" onClick={() => finish(onOpenFolder)}>
                <FolderOpen size={15} aria-hidden="true" /> Open a folder
              </button>
              <button type="button" className="btn btn-primary" onClick={() => finish(onCreateProject)}>
                <Sparkles size={15} aria-hidden="true" /> Start a project
              </button>
            </div>
            {availableTools.length > 0 && (
              <p className="frg-foot">Available coding agents · {availableTools.map((tool) => tool.display_name).join(', ')}</p>
            )}
            {accounts && !accounts.agents_unavailable_here && availableTools.length === 0 && (
              <div className="frg-next">
                <p className="frg-foot">The {ARCHITECT} can write code. If you use a coding agent already, connect one to build with it.</p>
                <button type="button" className="frg-link" onClick={onOpenAccounts}>Connect a coding agent</button>
              </div>
            )}
            {accountsProblem && (
              <button type="button" className="frg-link" onClick={loadAccounts}>Check available coding agents again</button>
            )}
            <button type="button" className="frg-link" onClick={() => finish(onOpenProviders)}>AI provider settings</button>
          </section>
        )}
        {step === 'later' && (
          <section className="frg-body">
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              Explore first, connect later
            </h2>
            <p className="frg-lead">
              Without a model you can look around and set up projects. The {GUIDE} and the {ARCHITECT} start working once a model
              is connected.
            </p>
            <div className="frg-options">
              <button type="button" className="frg-option plain" onClick={showDemo}>
                <PlayCircle size={18} aria-hidden="true" />
                <span>
                  <strong>See a demonstration</strong>
                  <small>A recorded, simulated run: planning, a failed test and its correction, an approval, and a safe stop.</small>
                </span>
              </button>
              <button type="button" className="frg-option plain" onClick={() => onClose(false)}>
                <FolderOpen size={18} aria-hidden="true" />
                <span>
                  <strong>Look around the app</strong>
                  <small>Open a folder or start a project. Nothing goes to an AI service until a model is connected and you send a message.</small>
                </span>
              </button>
              <button type="button" className="frg-option plain" onClick={() => { onClose(false); onOpenProviders(); }}>
                <Settings2 size={18} aria-hidden="true" />
                <span>
                  <strong>Connect a model later</strong>
                  <small>Settings › AI providers. This guide is also in Help.</small>
                </span>
              </button>
            </div>
          </section>
        )}

        {step === 'demo' && (
          <section className="frg-body">
            <h2 id={titleId} ref={headingRef} tabIndex={-1}>
              How Deciplain works
            </h2>
            <DemoWalkthrough headingId={titleId} compact />
            <div className="frg-actions">
              <button type="button" className="btn btn-secondary" onClick={() => onClose(false)}>
                Close
              </button>
              <button type="button" className="btn btn-primary" onClick={() => setStep(allRolesConfigured ? 'ready' : 'source')} disabled={!settings}>
                {allRolesConfigured ? 'Continue to projects' : 'Connect a model'}
              </button>
            </div>
          </section>
        )}
      </div>
    </dialog>
  );
};
