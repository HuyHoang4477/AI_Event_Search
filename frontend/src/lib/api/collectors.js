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

/** Mã cài đặt 24 giờ, dùng cho nhiều máy; agent tự báo tên máy khi cài. */
export async function createEnrollCode() {
  const { data } = await apiClient.post("/api/collectors/enroll-codes");
  return data;
}

export async function renameCollector(id, hostName) {
  const { data } = await apiClient.patch(`/api/collectors/${id}`, { host_name: hostName });
  return data;
}

export async function collectorBatches(id) {
  const { data } = await apiClient.get("/api/collectors/" + id + "/batches");
  return data;
}

export async function collectorEvents(id, limit = 50) {
  const { data } = await apiClient.get("/api/collectors/" + id + "/events", { params: { limit } });
  return data;
}
