import { type QueryKey, keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { useToast } from "../ui/feedback";
import { ApiError, api } from "./api";

type Params = Record<string, unknown>;

/** Reads from the API. The path and its parameters are the cache key. */
export function useApi<T = any>(path: string | null, params?: Params, options: { every?: number; keep?: boolean } = {}) {
  return useQuery<T, ApiError>({
    queryKey: [path, params ?? {}],
    queryFn: () => api.get<T>(path as string, params),
    enabled: path !== null,
    refetchInterval: options.every,
    placeholderData: options.keep ? keepPreviousData : undefined,
  });
}

type Action<V, R> = {
  /** Shown when it works. */
  done?: string | ((result: R, input: V) => string);
  /** Paths whose cached data is now out of date. Everything, unless given. */
  refresh?: string[];
  onDone?: (result: R, input: V) => void;
  /** Set when the form shows its own field errors. */
  quiet?: boolean;
};

/** Changes something, then refreshes what is on screen and says what happened. */
export function useAction<V = void, R = any>(run: (input: V) => Promise<R>, { done, refresh, onDone, quiet }: Action<V, R> = {}) {
  const client = useQueryClient();
  const toast = useToast();
  return useMutation<R, ApiError, V>({
    mutationFn: run,
    onSuccess: async (result, input) => {
      const stale = (key: QueryKey) => typeof key[0] === "string" && (!refresh || refresh.some((path) => (key[0] as string).startsWith(path)));
      void client.invalidateQueries({ predicate: (query) => stale(query.queryKey) });
      if (done) toast(typeof done === "function" ? done(result, input) : done);
      onDone?.(result, input);
    },
    onError: (error) => {
      if (!quiet || !Object.keys(error.fields ?? {}).length) toast(error.message, "bad");
    },
  });
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

/** Filters kept in the address bar, so a filtered list can be reloaded, bookmarked or shared. */
export function useFilters<T extends Record<string, string>>(defaults: T): [T, (change: Partial<T>) => void] {
  const [search, setSearch] = useSearchParams();
  const values = Object.fromEntries(Object.entries(defaults).map(([key, fallback]) => [key, search.get(key) ?? fallback])) as T;
  const change = (next: Partial<T>) =>
    setSearch(
      (current) => {
        const params = new URLSearchParams(current);
        for (const [key, value] of Object.entries(next)) {
          if (value && value !== defaults[key]) params.set(key, value);
          else params.delete(key);
        }
        if (!("page" in next)) params.delete("page");
        return params;
      },
      { replace: true },
    );
  return [values, change];
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · Satrika` : "Satrika";
  }, [title]);
}
