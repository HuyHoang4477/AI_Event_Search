import { apiClient } from "./client";

export async function listCollectors() {
  const { data } = await apiClient.get("/api/collectors");
  return data.items ?? [];
}

export async function provisionCollector(payload) {
  const { data } = await apiClient.post("/api/collectors/provision", payload);
  return data;
}

export async function collectorAction(id, action) {
  const { data } = await apiClient.post(`/api/collectors/${id}/${action}`);
  return data;
}
