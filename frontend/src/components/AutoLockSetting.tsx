import React, { useEffect, useState } from 'react';
import { TimerReset } from 'lucide-react';
import { orchestratorApi } from '../orchestratorApi';

const LABEL: Record<number, string> = { 0: 'Never', 15: '15 min', 60: '1 hour', 240: '4 hours' };

/** Locks the window after a time without use. Off at first: the window stays open until the owner locks it. */
export const AutoLockSetting: React.FC = () => {
  const [minutes, setMinutes] = useState<number | null>(null);
  const [choices, setChoices] = useState<number[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    orchestratorApi.getAutoLock().then(
      (r) => {
        setMinutes(r.minutes);
        setChoices(r.choices);
      },
      () => setFailed(true)
    );
  }, []);

  if (failed && minutes === null) return null;
  const choose = async (value: number) => {
    setFailed(false);
    try {
      setMinutes((await orchestratorApi.setAutoLock(value)).minutes);
    } catch {
      setFailed(true);
    }
  };
  return (
    <div className="desk-menu-row desk-appearance" role="group" aria-label="Lock by itself">
      <TimerReset size={16} aria-hidden="true" />
      <span>
        <strong>Lock by itself</strong>
        <small>{failed ? 'This could not be saved. Try again.' : 'After this time without use'}</small>
      </span>
      <span className="desk-segments">
        {choices.map((c) => (
          <button key={c} type="button" aria-pressed={minutes === c} onClick={() => void choose(c)}>
            {LABEL[c] ?? `${c} min`}
          </button>
        ))}
      </span>
    </div>
  );
};
