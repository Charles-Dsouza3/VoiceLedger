import { createAuthClient } from "@neondatabase/auth";
export const auth = createAuthClient(
  "https://ep-morning-sunset-bijm7jwf.neonauth.c-5.ap-southeast-1.aws.neon.tech/neondb/auth",
);
export async function sessionHeaders() {
  const { data } = await auth.token({query:{}});
  if (!data?.token) throw Error("Your session expired. Sign in again.");
  return { "X-Session": data.token, "X-VoiceLedger": "1" };
}
export async function profile(body?: { name: string; claim: string }) {
  const r = await fetch("/api/account", {
    method: body ? "POST" : "GET",
    headers: {
      ...(await sessionHeaders()),
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Account unavailable. Please sign in again.",
    );
  return data.business as string | null;
}

