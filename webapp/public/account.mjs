// Import from the dashboard. Invoke mutations only on explicit user actions.
export const loginURL = "/api/auth/google/login";
async function api(path, data) {
  const response = await fetch(
    "/api/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        },
  );
  if (!response.ok)
    throw Error("Account request failed (" + response.status + ")");
  return response.json();
}
export const me = () => api("auth/google/me");
export const logout = () => api("auth/google/logout", {});
export const saveConsent = (flags) => api("auth/google/consent", flags);
export const submitFeedback = (record) => api("feedback/submit", record);
export const history = () => api("feedback/history");
export async function uploadToStudio(blob) {
  const { url, token } = await api("auth/google/ingest-token", {});
  const response = await fetch(url, {
    method: "POST",
    redirect: "error",
    credentials: "omit",
    referrerPolicy: "no-referrer",
    headers: { Authorization: "Bearer " + token, "Content-Type": blob.type },
    body: blob,
  });
  if (!response.ok)
    throw Error("Studio upload failed (" + response.status + ")");
  return response.json();
}
