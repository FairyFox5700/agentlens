/** Server-side runtime configuration. Never import this from a client component. */
export interface ServerConfig {
  apiUrl: string;
  apiKey: string | null;
}

export function getServerConfig(env: NodeJS.ProcessEnv = process.env): ServerConfig {
  const apiUrl = (env.AGENTLENS_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
  const apiKey = env.AGENTLENS_API_KEY?.trim() || null;
  return { apiUrl, apiKey };
}
