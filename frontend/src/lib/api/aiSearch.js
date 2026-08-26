import { apiClient } from "./client";
import { mockEvents } from "@/lib/mock-data";

export async function searchWithFallback(prompt) {
  try {
    const res = await apiClient.post("/ai-search", { prompt });
    return {
      mode: "AI",
      prompt,
      dsl: res.data?.dsl ?? null,
      results: res.data?.results ?? mockEvents
    };
  } catch (error) {
    return {
      mode: "FALLBACK",
      prompt,
      dsl: null,
      results: mockEvents,
      error: error instanceof Error ? error.message : "AI Search unavailable"
    };
  }
}
