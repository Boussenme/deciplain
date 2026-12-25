import type { DiscoveredModel, IntelligenceProvider, ModelPricing } from './orchestratorTypes';

// What a listed model costs, in the provider's own numbers. "Free" means the provider lists every price as zero.

export function isFreePrice(p: ModelPricing | null | undefined): boolean {
  return Boolean(p && Number(p.input_per_mtok) === 0 && Number(p.output_per_mtok) === 0 && !Number(p.per_request || 0));
}

/** The price in one short phrase, for a list. Empty when the provider lists none. */
export function shortPrice(p: ModelPricing | null | undefined): string {
  if (!p) return '';
  if (isFreePrice(p)) return 'free';
  const usd = (v: string) => `$${Number(Number(v).toPrecision(3))}`;
  const tokens = Number(p.input_per_mtok) || Number(p.output_per_mtok) ? `${usd(p.input_per_mtok)} in / ${usd(p.output_per_mtok)} out` : '';
  const request = Number(p.per_request || 0) ? `${usd(p.per_request as string)} per request` : '';
  return [tokens, request].filter(Boolean).join(' + ');
}

/** The full sentence shown under a chosen model. */
export function priceSentence(p: ModelPricing | null | undefined): string {
  if (!p) return '';
  const who = p.source === 'provider_listed' ? 'listed by the provider' : 'entered by you';
  if (isFreePrice(p)) return p.source === 'provider_listed' ? 'Free, as listed by the provider.' : 'Free, by the prices you entered.';
  return `Costs money: ${shortPrice(p)}${Number(p.input_per_mtok) || Number(p.output_per_mtok) ? ' (USD per million tokens)' : ''}, ${who}.`;
}

export function modelLabel(m: DiscoveredModel, provider: IntelligenceProvider | undefined): string {
  const name = m.display_name && m.display_name !== m.model_id ? `${m.display_name} (${m.model_id})` : m.model_id;
  const price = provider?.billing === 'none' ? '' : shortPrice(m.pricing);
  return price ? `${name} · ${price}` : name;
}

export function filterModels(models: DiscoveredModel[], freeOnly: boolean, text: string): DiscoveredModel[] {
  const q = text.trim().toLowerCase();
  return models.filter((m) => (!freeOnly || isFreePrice(m.pricing)) && (!q || `${m.model_id} ${m.display_name || ''}`.toLowerCase().includes(q)));
}

/** Whether "Free" and "All" can be told apart for this provider. */
export function hasFreeModels(models: DiscoveredModel[], provider: IntelligenceProvider | undefined): boolean {
  return provider?.billing !== 'none' && models.some((m) => isFreePrice(m.pricing));
}
