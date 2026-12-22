export const ROLE_LABELS = {
  analyst: "Chuyên viên SOC",
  senior_analyst: "Trưởng nhóm / Trưởng ca SOC",
  admin: "Quản trị viên"
};

export function isLeadOrAdmin(role) {
  return role === "senior_analyst" || role === "admin";
}

export function isAdminRole(role) {
  return role === "admin";
}
