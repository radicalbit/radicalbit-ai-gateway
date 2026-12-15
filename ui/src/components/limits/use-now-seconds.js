import { useEffect, useState } from 'react';

const TICK_MS = 30_000;

const nowSeconds = () => Date.now() / 1000;

// The current time in seconds, refreshed every 30 s by default: enough for "resets in N min".
function useNowSeconds(tickMs = TICK_MS) {
  const [now, setNow] = useState(nowSeconds);

  useEffect(() => {
    const interval = setInterval(() => {
      setNow(nowSeconds());
    }, tickMs);

    return () => {
      clearInterval(interval);
    };
  }, [tickMs]);

  return now;
}

export default useNowSeconds;
