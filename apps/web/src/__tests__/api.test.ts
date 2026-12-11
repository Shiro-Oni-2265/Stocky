import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch, getAuthToken, setAuthToken } from "@/lib/api";

describe("apiFetch", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    setAuthToken(null);
  });

  it("stores token in-memory, attaches Authorization header, and parses JSON", async () => {
    setAuthToken("token-123");
    expect(getAuthToken()).toBe("token-123");
    expect(localStorage.getItem("stocky_token")).toBeNull();

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const res = await apiFetch<{ ok: boolean }>("/health");
    expect(res.ok).toBe(true);
    const [, init] = fetchMock.mock.calls[0];
    const headers = init.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer token-123");
    expect(init.credentials).toBe("include");
  });

  it("refreshes access token once on 401 and retries request", async () => {
    setAuthToken("expired-token");
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Expired" }), { status: 401 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ access_token: "fresh-token" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "u1" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const me = await apiFetch<{ id: string }>("/auth/me");
    expect(me.id).toBe("u1");
    expect(getAuthToken()).toBe("fresh-token");
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("throws ApiError with detail message on error responses", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Forbidden action" }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/organizations/users")).rejects.toMatchObject({
      name: "Error",
      status: 403,
      message: "Forbidden action",
    } as Partial<ApiError>);
  });
});
