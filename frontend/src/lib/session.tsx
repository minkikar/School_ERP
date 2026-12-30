import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { ApiError, api, hasToken, refresh, request, setSignedOutHandler, setToken } from "./api";
import { onColor } from "./format";
import type { Feature, Permission } from "./names";

export type Child = { id: string; name: string; admission_no: string; section: string | null; section_id: string | null; roll_no: number | null; photo_file_id: string | null; status: string };

export type Me = {
  user: { id: string; name: string; email: string | null; platform_role: string | null; must_change_password: boolean };
  memberships: { id: string; school: string; city: string; status: string; roles: string[] }[];
  membership_id: string | null;
  portal: string;
  roles: string[];
  scope: string;
  permissions: string[];
  features: string[];
  employee_id: string | null;
  student_id: string | null;
  guardian_id: string | null;
  school?: { id: string; name: string; slug: string; status: string; city: string; state: string; board_code: string | null; brand_color: string; logo_file_id: string | null; setup_complete: boolean };
  subscription?: { plan: string; status: string; period_end: string };
  year?: { id: string; name: string; starts_on: string; ends_on: string } | null;
  unread?: number;
  children?: Child[];
};

type Session = {
  me: Me | null;
  ready: boolean;
  /** True when the person holds any of these. */
  can: (...permissions: Permission[]) => boolean;
  has: (feature: Feature) => boolean;
  signIn: (identifier: string, password: string) => Promise<Me>;
  adopt: (token: string) => Promise<Me>;
  signOut: () => Promise<void>;
  reload: () => Promise<unknown>;
};

const Context = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(Context);
  if (!session) throw new Error("useSession needs a SessionProvider");
  return session;
}

/** For pages that only render once someone is signed in. */
export function useMe(): Me {
  const { me } = useSession();
  if (!me) throw new Error("Not signed in");
  return me;
}

export const homeOf = (me: Me): string => {
  if (me.user.must_change_password) return "/change-password";
  if (!me.school) return me.user.platform_role ? "/console" : "/no-school";
  if (me.portal === "parent") return "/family";
  if (me.portal === "student") return "/learn";
  return "/app";
};

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [ready, setReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);

  const { data: me = null } = useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<Me>("/auth/me"),
    enabled: signedIn,
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
  });

  useEffect(() => {
    setSignedOutHandler(() => {
      setSignedIn(false);
      client.clear();
    });
    let live = true;
    void (async () => {
      const ok = hasToken() || (await refresh());
      if (ok) await client.fetchQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/auth/me") }).catch(() => undefined);
      if (live) {
        setSignedIn(ok);
        setReady(true);
      }
    })();
    return () => void (live = false);
  }, [client]);

  // White-label: the school's colour drives every brand token.
  const color = me?.school?.brand_color;
  useEffect(() => {
    const root = document.documentElement.style;
    if (color && /^#[0-9a-f]{6}$/i.test(color)) {
      root.setProperty("--school", color);
      root.setProperty("--on-school", onColor(color));
    } else {
      root.removeProperty("--school");
      root.removeProperty("--on-school");
    }
  }, [color]);

  const adopt = useCallback(
    async (token: string) => {
      setToken(token);
      client.clear();
      const fresh = await client.fetchQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/auth/me") });
      setSignedIn(true);
      return fresh;
    },
    [client],
  );

  const value = useMemo<Session>(() => {
    const permissions = new Set(me?.permissions);
    const features = new Set(me?.features);
    return {
      me: signedIn ? me : null,
      ready: ready && (!signedIn || me !== null),
      can: (...wanted) => wanted.some((p) => permissions.has(p)),
      has: (feature) => features.has(feature),
      adopt,
      signIn: async (identifier, password) => adopt((await api.post<{ access_token: string }>("/auth/login", { identifier, password })).access_token),
      signOut: async () => {
        await request("/auth/logout", { method: "POST" }).catch(() => undefined);
        setToken(null);
        setSignedIn(false);
        client.clear();
      },
      reload: () => client.invalidateQueries({ queryKey: ["me"] }),
    };
  }, [me, signedIn, ready, adopt, client]);

  return <Context value={value}>{children}</Context>;
}
