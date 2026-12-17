import { createAuthClient } from "@neondatabase/auth";
export const auth = createAuthClient(
  "https://ep-morning-sunset-bijm7jwf.neonauth.c-5.ap-southeast-1.aws.neon.tech/neondb/auth",
);
// The Neon adapter caches /token and /get-session under the same key.
export async function sessionHeaders(
  force = false,
): Promise<Record<string, string>> {
  const { data, error } = await auth.getSession({
    query: {},
    ...(force ? { fetchOptions: { headers: { "X-Force-Fetch": "1" } } } : {}),
  });
  const token = data?.session?.token;
  if (!token || token.split(".").length !== 3) {
    if (!force) return sessionHeaders(true);
    throw Error(
      error?.message ||
        "Unable to restore your sign-in. Allow cookies for VoiceLedger and sign in again.",
    );
  }
  return { "X-Session": token, "X-VoiceLedger": "1" };
}
export async function profile(
  body?: { name: string; claim: string },
  retry = true,
): Promise<string | null> {
  const r = await fetch("/api/account", {
    method: body ? "POST" : "GET",
    headers: {
      ...(await sessionHeaders(!retry)),
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401 && retry)
    return profile(body, false) as Promise<string | null>;
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Account unavailable. Please sign in again.",
    );
  return data.business as string | null;
}
