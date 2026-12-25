import React from 'react';
import type { DiscoveredModel, IntelligenceProvider } from '../orchestratorTypes';
import { filterModels, hasFreeModels } from '../modelPricing';
import './ModelFilter.css';

interface ModelFilterProps {
  models: DiscoveredModel[];
  provider: IntelligenceProvider | undefined;
  freeOnly: boolean;
  onFreeOnly: (v: boolean) => void;
  text: string;
  onText: (v: string) => void;
}

/** "Free" or "All", and a search field. Free is offered only when the provider lists models at no cost. */
export const ModelFilter: React.FC<ModelFilterProps> = ({ models, provider, freeOnly, onFreeOnly, text, onText }) => (
  <div className="model-filter">
    {hasFreeModels(models, provider) && (
      <div className="model-filter-price" role="group" aria-label="Which models to show">
        <button type="button" aria-pressed={freeOnly} onClick={() => onFreeOnly(true)}>
          Free ({filterModels(models, true, '').length})
        </button>
        <button type="button" aria-pressed={!freeOnly} onClick={() => onFreeOnly(false)}>
          All ({models.length})
        </button>
      </div>
    )}
    <input type="search" aria-label="Search models" placeholder="Search models" value={text} onChange={(e) => onText(e.target.value)} />
  </div>
);
