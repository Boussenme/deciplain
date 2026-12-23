// The first-run guide's list of services: what each one offers and where to get what it needs. Addresses and options
// come from the server's presets (integration/runtime_config.py). Any other service can be added as a custom provider.

export const LOCAL_PRESETS = ['ollama', 'lmstudio', 'llamacpp', 'vllm'];

export const ONLINE_HINT: Record<string, string> = {
  openrouter: 'One key for many models, some free',
  openai: 'GPT models',
  anthropic: 'Claude models',
  gemini: 'Gemini models',
  mistral: 'Mistral models',
  deepseek: 'DeepSeek models',
  xai: 'Grok models',
  groq: 'Open models, hosted by Groq',
  huggingface: 'Open models from several hosts',
  nvidia: 'Open models, hosted by NVIDIA',
  together: 'Open models, hosted',
  fireworks: 'Open models, hosted',
  cerebras: 'Open models, hosted by Cerebras',
  cohere: 'Command models',
  moonshot: 'Kimi models',
  zai: 'GLM models',
  qwen: 'Qwen models',
  minimax: 'MiniMax models',
  ollama_cloud: 'Open models, hosted by Ollama',
};
export const ONLINE_PRESETS = Object.keys(ONLINE_HINT);

export interface PresetHelp {
  text: string;
  link: string;
  linkText: string;
  extra?: { link: string; linkText: string };
}

const ownAccount = (name: string, link: string): PresetHelp => ({
  text: `Create a key in your ${name} account. Usage and prices are the ones of that account.`,
  link,
  linkText: 'Create a key',
});

// Links go to the vendor's own pages (first seven checked 18 Dec 2026, the others 23 Dec 2026).
export const PRESET_HELP: Record<string, PresetHelp> = {
  openrouter: {
    text: 'Sign in at OpenRouter and create a key. Some models are offered free; they are marked in the next step.',
    link: 'https://openrouter.ai/settings/keys',
    linkText: 'Create an OpenRouter key',
    extra: { link: 'https://openrouter.ai/models?max_price=0', linkText: 'Free models' },
  },
  openai: {
    text: 'Create a key in your OpenAI account. OpenAI charges your account for use, at its own prices.',
    link: 'https://platform.openai.com/api-keys',
    linkText: 'Create an OpenAI key',
  },
  anthropic: {
    text: 'Create a key in your Claude Platform account. Anthropic charges your account for use, at its own prices.',
    link: 'https://platform.claude.com/settings/keys',
    linkText: 'Create an Anthropic key',
  },
  gemini: ownAccount('Google AI Studio', 'https://aistudio.google.com/apikey'),
  mistral: ownAccount('Mistral AI', 'https://console.mistral.ai/api-keys'),
  deepseek: ownAccount('DeepSeek', 'https://platform.deepseek.com/api_keys'),
  xai: ownAccount('xAI', 'https://console.x.ai'),
  groq: ownAccount('Groq', 'https://console.groq.com/keys'),
  huggingface: ownAccount('Hugging Face', 'https://huggingface.co/settings/tokens'),
  nvidia: ownAccount('NVIDIA', 'https://build.nvidia.com/settings/api-keys'),
  together: ownAccount('Together AI', 'https://api.together.ai/settings/api-keys'),
  fireworks: ownAccount('Fireworks AI', 'https://app.fireworks.ai/settings/users/api-keys'),
  cerebras: ownAccount('Cerebras', 'https://cloud.cerebras.ai'),
  cohere: ownAccount('Cohere', 'https://dashboard.cohere.com/api-keys'),
  moonshot: ownAccount('Moonshot AI', 'https://platform.moonshot.ai/console/api-keys'),
  zai: ownAccount('Z.ai', 'https://z.ai/manage-apikey/apikey-list'),
  qwen: ownAccount('Alibaba Cloud Model Studio', 'https://bailian.console.alibabacloud.com/?tab=model#/api-key'),
  minimax: ownAccount('MiniMax', 'https://platform.minimax.io/console/keys'),
  ollama_cloud: ownAccount('Ollama', 'https://ollama.com/settings/keys'),
  ollama: {
    text: 'Install Ollama, then download a model with "ollama pull" and a model name. No key needed.',
    link: 'https://ollama.com/download',
    linkText: 'Get Ollama',
  },
  lmstudio: {
    text: 'Install LM Studio, load a model and start its local server (in the app, or with "lms server start"). No key needed.',
    link: 'https://lmstudio.ai/download',
    linkText: 'Get LM Studio',
  },
  llamacpp: {
    text: 'Start the llama.cpp server with a model, then enter the address it prints, followed by /v1. No key needed.',
    link: 'https://github.com/ggml-org/llama.cpp',
    linkText: 'llama.cpp',
  },
  vllm: {
    text: 'Start it with "vllm serve" and a model name, then enter its address followed by /v1. No key needed.',
    link: 'https://docs.vllm.ai/en/stable/getting_started/quickstart/',
    linkText: 'vLLM quickstart',
  },
};
