import { useEffect, useState } from 'react';
import { streamEvents } from '../api';
import type { RunEvent } from '../types';

/** One authenticated event subscription for the selected experiment. */
export function useRunEvents(runID?: string) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [finished, setFinished] = useState(false);
  useEffect(() => {
    setEvents([]);
    setConnected(false);
    setFinished(false);
    if (!runID) return;
    const controller = new AbortController();
    let lastID = 0;
    let terminalSeen = false;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    const loop = async () => {
      while (!controller.signal.aborted) {
        try {
          await streamEvents(runID, lastID, event => {
            if (controller.signal.aborted) return;
            setConnected(true);
            lastID = Math.max(lastID, event.id);
            terminalSeen ||= ['completed', 'failed', 'cancelled'].includes(event.type);
            setEvents(previous => previous.some(item => item.id === event.id)
              ? previous
              : [...previous, event].sort((a, b) => a.id - b.id).slice(-1500));
          }, controller.signal);
        } catch {
          if (!controller.signal.aborted) setConnected(false);
        }
        if (!controller.signal.aborted) setConnected(false);
        if (terminalSeen) {
          if (!controller.signal.aborted) setFinished(true);
          return;
        }
        if (!controller.signal.aborted) await new Promise<void>(resolve => {
          const finish = () => {
            clearTimeout(retryTimer);
            controller.signal.removeEventListener('abort', finish);
            resolve();
          };
          retryTimer = setTimeout(finish, 2500);
          controller.signal.addEventListener('abort', finish, { once: true });
        });
      }
    };
    void loop();
    return () => { controller.abort(); clearTimeout(retryTimer); };
  }, [runID]);
  return { events, connected, finished };
}
