import { describe, expect, it } from "vitest";
import { getServerConfig } from "./config";

describe("server config", () => {
  it("reads URL and key from the environment", () => {
    expect(getServerConfig({ AGENTLENS_API_URL: "http://api:8000///", AGENTLENS_API_KEY: " al_secret " } as unknown as NodeJS.ProcessEnv)).toEqual({ apiUrl: "http://api:8000", apiKey: "al_secret" });
  });
  it("has no default key and treats blank as unset", () => {
    expect(getServerConfig({} as NodeJS.ProcessEnv).apiKey).toBeNull();
    expect(getServerConfig({ AGENTLENS_API_KEY: "  " } as unknown as NodeJS.ProcessEnv).apiKey).toBeNull();
  });
});
