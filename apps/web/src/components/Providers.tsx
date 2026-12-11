"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { I18nProvider } from "@/lib/i18n";
import { apiFetch, getAuthToken, refreshAccessToken, setAuthToken } from "@/lib/api";

export interface UserProfile {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: string;
  preferred_locale: string;
}

export interface StoreOption {
  id: string;
  code: string;
  name: string;
  capacity_units: number;
  is_active: boolean;
}

interface WorkspaceContextValue {
  stores: StoreOption[];
  selectedStoreId: string;
  setSelectedStoreId: (storeId: string) => void;
}

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  refreshUser: () => Promise<void>;
  setSession: (token: string, user: UserProfile) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

function WorkspaceProvider({
  user,
  children,
}: {
  user: UserProfile | null;
  children: React.ReactNode;
}) {
  const [selectedStoreId, setSelectedStoreIdState] = useState<string>("");

  useEffect(() => {
    if (typeof window !== "undefined") {
      const saved = localStorage.getItem("stocky_selected_store");
      if (saved) setSelectedStoreIdState(saved);
    }
  }, []);

  const { data: stores = [] } = useQuery({
    queryKey: ["stores", user?.organization_id],
    queryFn: () => apiFetch<StoreOption[]>("/stores"),
    enabled: Boolean(user),
  });

  useEffect(() => {
    if (selectedStoreId && stores.length > 0 && !stores.some((s) => s.id === selectedStoreId)) {
      setSelectedStoreIdState("");
      if (typeof window !== "undefined") localStorage.removeItem("stocky_selected_store");
    }
  }, [selectedStoreId, stores]);

  const setSelectedStoreId = (storeId: string) => {
    setSelectedStoreIdState(storeId);
    if (typeof window !== "undefined") {
      if (storeId) localStorage.setItem("stocky_selected_store", storeId);
      else localStorage.removeItem("stocky_selected_store");
    }
  };

  return (
    <WorkspaceContext.Provider value={{ stores, selectedStoreId, setSelectedStoreId }}>
      {children}
    </WorkspaceContext.Provider>
  );
}

function ThemeProvider({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { staleTime: 15_000, retry: 1 },
        },
      })
  );
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = async () => {
    let token = getAuthToken();
    if (!token) {
      token = await refreshAccessToken();
    }
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await apiFetch<UserProfile>("/auth/me");
      setUser(me);
    } catch {
      setAuthToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refreshUser();
  }, []);

  const setSession = (token: string, u: UserProfile) => {
    setAuthToken(token);
    setUser(u);
  };

  const logout = () => {
    apiFetch("/auth/logout", { method: "POST" }).catch(() => {});
    setAuthToken(null);
    setUser(null);
    queryClient.clear();
  };

  return (
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <AuthContext.Provider value={{ user, loading, refreshUser, setSession, logout }}>
          <WorkspaceProvider user={user}>
            <ThemeProvider>{children}</ThemeProvider>
          </WorkspaceProvider>
        </AuthContext.Provider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside Providers");
  return ctx;
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    return { stores: [], selectedStoreId: "", setSelectedStoreId: () => {} } as WorkspaceContextValue;
  }
  return ctx;
}
