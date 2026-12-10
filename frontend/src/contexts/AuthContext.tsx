"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { User, UserRole } from "@/types";

const TOKEN_STORAGE_KEY = "pulsedesk_token";

interface AuthContextValue {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  login: (email: string, password: string, remember?: boolean) => Promise<void>;
  register: (params: {
    name: string;
    email: string;
    password: string;
    role: UserRole;
  }) => Promise<void>;
  logout: () => void;
  hasRole: (...roles: UserRole[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const storedToken =
      typeof window !== "undefined"
        ? localStorage.getItem(TOKEN_STORAGE_KEY) ||
          sessionStorage.getItem(TOKEN_STORAGE_KEY)
        : null;

    if (!storedToken) {
      setIsLoading(false);
      return;
    }

    api
      .getMe(storedToken)
      .then((profile) => {
        if (!active) return;
        setToken(storedToken);
        setUser(profile);
      })
      .catch(() => {
        if (!active) return;
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        sessionStorage.removeItem(TOKEN_STORAGE_KEY);
        setToken(null);
        setUser(null);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(
    async (email: string, password: string, remember = true) => {
      const res = await api.login({ email, password });
      if (remember) {
        localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
        sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      } else {
        sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
        localStorage.removeItem(TOKEN_STORAGE_KEY);
      }
      setToken(res.access_token);
      setUser(res.user);
    },
    []
  );

  const register = useCallback(
    async (params: {
      name: string;
      email: string;
      password: string;
      role: UserRole;
    }) => {
      await api.register(params);
      await login(params.email, params.password, true);
    },
    [login]
  );

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setUser(null);
  }, []);

  const hasRole = useCallback(
    (...roles: UserRole[]) => {
      if (!user) return false;
      return roles.includes(user.role);
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{ user, token, isLoading, login, register, logout, hasRole }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider");
  }
  return ctx;
}
