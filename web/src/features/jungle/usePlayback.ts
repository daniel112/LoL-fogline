import { useCallback, useEffect, useRef, useState } from "react";

/** Game-clock playback: `speed` game seconds per real second, stops at `max`; Play at the end restarts from `min`. */
export function usePlayback(max: number, initial = 0, min = 0) {
  const [t, setT] = useState(initial);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(30);
  const last = useRef<number | null>(null);

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    last.current = null;
    const tick = (now: number) => {
      const dt = last.current === null ? 0 : (now - last.current) / 1000;
      last.current = now;
      setT((prev) => {
        const next = prev + dt * speed;
        if (next >= max) {
          setPlaying(false);
          return max;
        }
        return next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed, max]);

  const toggle = useCallback(() => {
    setPlaying((p) => {
      if (!p) setT((cur) => (cur >= max || cur < min ? min : cur));
      return !p;
    });
  }, [max, min]);

  const seek = useCallback((value: number) => setT(Math.max(min, Math.min(max, value))), [max, min]);

  return { t, playing, speed, setSpeed, toggle, seek, stop: () => setPlaying(false) };
}
