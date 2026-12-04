import { useCallback, useEffect, useRef, useState } from 'react';

/** Keeps the last usable value while a new request is running or a provider is unavailable. */
export function useRefreshableData<T>(enabled: boolean, request: (signal: AbortSignal) => Promise<T | null>, initial: () => T) {
  const [data, setData] = useState(initial);
  const [failed, setFailed] = useState(false);
  const pending = useRef<{ controller: AbortController; result: Promise<boolean> } | null>(null);

  const refresh = useCallback(() => {
    if (!enabled) return Promise.resolve(false);
    if (pending.current) return pending.current.result;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    setFailed(false);
    const result = request(controller.signal).then(value => {
      if (pending.current?.controller !== controller) return false;
      if (value === null) {
        setFailed(true);
        return false;
      }
      setData(value);
      return true;
    }).catch(() => {
      if (pending.current?.controller === controller) setFailed(true);
      return false;
    }).finally(() => {
      clearTimeout(timer);
      if (pending.current?.controller === controller) pending.current = null;
    });
    pending.current = { controller, result };
    return result;
  }, [enabled, request]);

  useEffect(() => {
    if (!enabled) return;
    void refresh();
    return () => {
      const active = pending.current;
      pending.current = null;
      active?.controller.abort();
    };
  }, [enabled, refresh]);

  return { data, failed, refresh };
}
