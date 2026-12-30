import React, { useState } from 'react';
import { RefreshCw } from 'lucide-react';
import type { DiscoveredModel, IntelligenceProvider, ModelPricing } from '../orchestratorTypes';
import { filterModels, hasFreeModels, isFreePrice, modelLabel } from '../modelPricing';
import { ModelFilter } from './ModelFilter';

interface ModelPickerProps {
  /** For a <label> outside; otherwise `label` names the field. */
  id?: string;
  label?: string;
  placeholder: string;
  listLabel: string;
  provider: IntelligenceProvider | undefined;
  /** What the provider listed, once it was asked. */
  found: { models: DiscoveredModel[]; error: string | null } | undefined;
  value: string;
  price: ModelPricing | null;
  asking: boolean;
  busy: boolean;
  onAsk: () => void;
  onType: (modelId: string) => void;
  onPick: (model: DiscoveredModel) => void;
}

/** A model by name, or from the provider's own list. The same for the main model and the fallback. */
export const ModelPicker: React.FC<ModelPickerProps> = ({
  id, label, placeholder, listLabel, provider, found, value, price, asking, busy, onAsk, onType, onPick,
}) => {
  // Which listed models to show. null: free ones first when there are any, unless a paid model is chosen.
  const [freeOnly, setFreeOnly] = useState<boolean | null>(null);
  const [search, setSearch] = useState('');
  const listed = found?.models || [];
  const showFree = hasFreeModels(listed, provider) && (freeOnly ?? !(price && !isFreePrice(price)));
  const shown = filterModels(listed, showFree, search);
  return (
    <>
      <div className="provider-inline">
        <input id={id} type="text" aria-label={label} value={value} maxLength={200} placeholder={placeholder} onChange={(e) => onType(e.target.value)} />
        {provider && (
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={onAsk}>
            <RefreshCw size={14} aria-hidden="true" />
            {asking ? 'Asking…' : 'Show models'}
          </button>
        )}
      </div>
      {found?.error && <p className="system-control-note">{found.error} You can still type the model identifier.</p>}
      {listed.length > 0 && (
        <>
          <ModelFilter models={listed} provider={provider} freeOnly={showFree} onFreeOnly={setFreeOnly} text={search} onText={setSearch} />
          <select
            className="model-list"
            aria-label={listLabel}
            size={Math.min(8, Math.max(3, shown.length))}
            value={value}
            onChange={(e) => {
              const m = listed.find((x) => x.model_id === e.target.value);
              if (m) onPick(m);
            }}
          >
            {/* Without it, the browser marks the first model although it was not chosen, and a click on it does nothing. */}
            {!shown.some((m) => m.model_id === value) && <option value={value} hidden />}
            {shown.length === 0 && <option disabled>No model matches your search</option>}
            {shown.map((m) => (
              <option key={m.model_id} value={m.model_id}>
                {modelLabel(m, provider)}
              </option>
            ))}
          </select>
        </>
      )}
    </>
  );
};
