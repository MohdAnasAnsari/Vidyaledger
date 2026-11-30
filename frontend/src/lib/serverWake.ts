/**
 * Wakes the API and tracks whether it is up.
 *
 * Render's free tier puts the server to sleep after ~15 idle minutes; the first request
 * then takes up to a minute or so. We ping the readiness probe as soon as the app starts
 * (before the person has typed anything). If it doesn't answer quickly, a 90-second
 * countdown starts and we keep pinging until it does. One shared state for the whole
 * app, so the login screen, the start-up splash and the signed-in shell all show the
 * same countdown.
 *
 * Render only wakes for requests sent straight to it: while it sleeps, a request that
 * comes through Vercel's /api rewrite just gets an instant 502 ("no-deploy"). So the
 * phone itself also calls the API's own address (VITE_API_WAKE_URL, set on Vercel builds)
 * to wake it, and keeps using /api to see when it is ready.
 */
import { useEffect, useState, useSyncExternalStore } from 'react';

export const WAKE_SECONDS = 90;
/** An awake server answers well within this; slower means it is starting up. */
const QUICK_MS = 1500;
/** Proxies give up on a cold request after ~30 s; abort earlier and simply ask again. */
const PING_TIMEOUT_MS = 20_000;
const GAP_MS = 3_000;
const GAP_OVERDUE_MS = 10_000;
/** Back in the app after this long: the server has probably gone to sleep again. */
const IDLE_RECHECK_MS = 10 * 60_000;
/** The API's direct health URL (empty: no direct wake call, e.g. local dev and E2E). */
const WAKE_URL = import.meta.env.VITE_API_WAKE_URL;
/** Don't send the direct wake call more often than this. */
const NUDGE_GAP_MS = 15_000;

export type WakePhase = 'idle' | 'checking' | 'waking' | 'ready';

interface WakeState {
  phase: WakePhase;
  /** When the countdown reaches zero (epoch ms), while waking. */
  deadline: number | null;
}

let state: WakeState = { phase: 'idle', deadline: null };
let lastOk = 0;
let running = false;
let nudging = false;
let lastNudge = 0;
const listeners = new Set<() => void>();
const readyListeners = new Set<() => void>();
let waiters: (() => void)[] = [];

function update(next: Partial<WakeState>): void {
  state = { ...state, ...next };
  for (const listener of listeners) listener();
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
const online = () => typeof navigator === 'undefined' || navigator.onLine;

async function ping(): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PING_TIMEOUT_MS);
  try {
    const response = await fetch('/api/v1/health', {
      cache: 'no-store',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    // Drain the (tiny) body, or the browser keeps the request open.
    await response.text();
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Wake the API by calling it directly. The answer can't be read (no-cors, cross-origin)
 * and doesn't need to be: arriving is what wakes it. Render holds the request open while
 * the server starts (about a minute), so one call is in flight at a time.
 */
function nudge(): void {
  if (!WAKE_URL || nudging || Date.now() - lastNudge < NUDGE_GAP_MS) return;
  nudging = true;
  lastNudge = Date.now();
  fetch(WAKE_URL, {
    mode: 'no-cors',
    cache: 'no-store',
    credentials: 'omit',
    referrerPolicy: 'no-referrer',
  })
    .then((response) => response.text()) // drain it, or the browser keeps the request open
    .catch(() => undefined)
    .finally(() => {
      nudging = false;
    });
}

/** Any successful API answer proves the server is up. */
export function markServerReady(): void {
  lastOk = Date.now();
  if (state.phase !== 'ready') {
    update({ phase: 'ready', deadline: null });
    for (const listener of readyListeners) listener();
  }
  const pending = waiters;
  waiters = [];
  for (const resolve of pending) resolve();
}

function startCountdown(): void {
  if (state.phase !== 'waking')
    update({ phase: 'waking', deadline: Date.now() + WAKE_SECONDS * 1000 });
}

async function run(): Promise<void> {
  if (state.phase !== 'waking') update({ phase: 'checking' });
  nudge(); // every app start / reopen / failed request: costs one tiny call when it is awake
  const first = ping();
  const quick = await Promise.race([first, sleep(QUICK_MS).then(() => null)]);
  if (quick === true) {
    markServerReady();
    return;
  }
  startCountdown();
  let ok = quick === null ? await first : false;
  while (!ok && online()) {
    if (state.phase === 'ready') return; // another request got through first
    const overdue = state.deadline !== null && Date.now() > state.deadline;
    await sleep(overdue ? GAP_OVERDUE_MS : GAP_MS);
    nudge(); // again if the last direct call ended without waking it
    ok = await ping();
  }
  if (ok) markServerReady();
  else update({ phase: 'idle', deadline: null }); // went offline; the offline banner takes over
}

/** Start waking the server (no-op if already doing so, or offline). */
export function wakeServer(): void {
  if (running || !online()) return;
  running = true;
  void run().finally(() => {
    running = false;
  });
}

/** A request failed because the server is asleep or unreachable. */
export function reportServerWaking(): void {
  if (state.phase === 'ready') update({ phase: 'checking' });
  wakeServer();
}

/** "Retry" after the countdown ran out: give it another 90 seconds. */
export function restartCountdown(): void {
  update({ phase: 'waking', deadline: Date.now() + WAKE_SECONDS * 1000 });
  wakeServer();
}

export function isServerReady(): boolean {
  return state.phase === 'ready';
}

/** Resolves once the server has answered. Starts waking it if needed. */
export function whenServerReady(): Promise<void> {
  if (state.phase === 'ready') return Promise.resolve();
  wakeServer();
  return new Promise((resolve) => waiters.push(resolve));
}

/** Called each time the server becomes reachable again (e.g. to refetch failed queries). */
export function onServerReady(listener: () => void): () => void {
  readyListeners.add(listener);
  return () => readyListeners.delete(listener);
}

/** Begin pinging at start-up, again when the connection returns or the app is reopened. */
export function installServerWake(): void {
  wakeServer();
  window.addEventListener('online', () => {
    if (state.phase !== 'ready') wakeServer();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && Date.now() - lastOk > IDLE_RECHECK_MS) {
      wakeServer();
    }
  });
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export interface ServerWake {
  phase: WakePhase;
  /** Countdown, whole seconds (0..90). */
  secondsLeft: number;
  /** The countdown ran out and the server still hasn't answered. */
  overdue: boolean;
  /** 0..1, how much of the countdown has passed. */
  progress: number;
  retry: () => void;
}

export function useServerWake(): ServerWake {
  const snapshot = useSyncExternalStore(subscribe, () => state);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (snapshot.phase !== 'waking') return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [snapshot.phase]);
  const left = snapshot.deadline
    ? Math.min(WAKE_SECONDS, Math.max(0, Math.ceil((snapshot.deadline - now) / 1000)))
    : WAKE_SECONDS;
  return {
    phase: snapshot.phase,
    secondsLeft: left,
    overdue: snapshot.phase === 'waking' && left === 0,
    progress: 1 - left / WAKE_SECONDS,
    retry: restartCountdown,
  };
}

/** 75 -> "1:15". */
export function formatCountdown(seconds: number): string {
  return `${String(Math.floor(seconds / 60))}:${String(seconds % 60).padStart(2, '0')}`;
}
