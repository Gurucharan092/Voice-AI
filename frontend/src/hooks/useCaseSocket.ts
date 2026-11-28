import { useEffect, useRef, useState } from 'react';
import { wsUrl } from '../lib/api';
import { supabase } from '../lib/supabase';
import type { WSMessage } from '../types/handover';

export function useCaseSocket<T = unknown>(
  path: string | null,
  onMessage: (msg: WSMessage<T>) => void,
  onReconnect?: () => void,
) {
  const [connected, setConnected] = useState(false);
  const onMessageRef = useRef(onMessage);
  const onReconnectRef = useRef(onReconnect);
  onMessageRef.current = onMessage;
  onReconnectRef.current = onReconnect;

  useEffect(() => {
    if (!path) {
      setConnected(false);
      return;
    }

    let ws: WebSocket | null = null;
    let closedByEffect = false;
    let retryMs = 1000;
    let retryTimer: number | undefined;

    const connect = async () => {
      if (closedByEffect) return;
      const { data } = await supabase?.auth.getSession() ?? { data: { session: null } };
      if (closedByEffect) return;
      if (!data.session?.access_token) {
        setConnected(false);
        retryTimer = window.setTimeout(connect, retryMs);
        retryMs = Math.min(retryMs * 2, 10000);
        return;
      }
      ws = new WebSocket(wsUrl(path), ['bearer', data.session.access_token]);

      ws.onopen = () => {
        setConnected(true);
        retryMs = 1000;
        onReconnectRef.current?.();
      };

      ws.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as WSMessage<T>;
          onMessageRef.current(parsed);
        } catch {
          // Ignore non-JSON frames
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!closedByEffect) {
          retryTimer = window.setTimeout(connect, retryMs);
          retryMs = Math.min(retryMs * 2, 10000);
        }
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        onReconnectRef.current?.();
      }
    };

    connect();
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      closedByEffect = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      document.removeEventListener('visibilitychange', handleVisibility);
      ws?.close();
    };
  }, [path]);

  return connected;
}
