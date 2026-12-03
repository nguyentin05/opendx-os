// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useCallback, useEffect, useRef, useState } from 'react';
import { RegistryRequestError, registryRequest } from './registry-client';
import { snapshotFrom } from './ai-center-types';
import type { MonitoringSnapshot, Registry } from './ai-center-types';

const pollInterval = 2000;
const retryDelays = [2000, 4000, 8000, 16000, 30000];

export type LivePollingState = 'idle' | 'loading' | 'ready' | 'stale' | 'error';

export function useLivePolling({
  token, enabled, paused, onSnapshot, onAuthLost,
}: {
  token: string;
  enabled: boolean;
  paused: boolean;
  onSnapshot: (snapshot: MonitoringSnapshot) => void;
  onAuthLost: (message: string) => void;
}) {
  const [state, setState] = useState<LivePollingState>('idle');
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const enabledRef = useRef(enabled);
  const pausedRef = useRef(paused);
  const tokenRef = useRef(token);
  const onSnapshotRef = useRef(onSnapshot);
  const onAuthLostRef = useRef(onAuthLost);
  onSnapshotRef.current = onSnapshot;
  onAuthLostRef.current = onAuthLost;

  const timer = useRef<ReturnType<typeof setTimeout>>();
  const abort = useRef<AbortController | null>(null);
  const inFlight = useRef(false);
  const generation = useRef(0);
  const retry = useRef(0);
  const blocked = useRef(false);
  const mounted = useRef(true);

  const clearTimer = useCallback(() => {
    if (timer.current !== undefined) {
      clearTimeout(timer.current);
      timer.current = undefined;
    }
  }, []);

  const stop = useCallback(() => {
    generation.current += 1;
    clearTimer();
    abort.current?.abort();
    abort.current = null;
    inFlight.current = false;
  }, [clearTimer]);

  const fetchRef = useRef<(manual: boolean) => void>(() => {});

  const schedule = useCallback((delay: number) => {
    clearTimer();
    if (!mounted.current || !enabledRef.current || pausedRef.current || blocked.current) return;
    timer.current = setTimeout(() => fetchRef.current(false), Math.max(0, delay));
  }, [clearTimer]);

  const fetchNow = useCallback(async (manual: boolean) => {
    if (!mounted.current || blocked.current) return;
    if (!manual && (!enabledRef.current || pausedRef.current)) return;
    if (inFlight.current) return;

    clearTimer();
    inFlight.current = true;
    setRefreshing(true);
    setState(current => current === 'idle' || current === 'error' ? 'loading' : current);

    const generationAtStart = generation.current;
    const controller = new AbortController();
    abort.current = controller;
    try {
      const value = await registryRequest<Registry>(tokenRef.current, controller.signal, '/registry');
      if (!mounted.current || generationAtStart !== generation.current || controller.signal.aborted) return;
      onSnapshotRef.current(snapshotFrom(value));
      setState('ready');
      setError('');
      retry.current = 0;
      if (enabledRef.current && !pausedRef.current) schedule(pollInterval);
    } catch (reason) {
      if (!mounted.current || generationAtStart !== generation.current || controller.signal.aborted) return;
      if (reason instanceof RegistryRequestError && (reason.status === 401 || reason.status === 403)) {
        blocked.current = true;
        setState('error');
        setError(reason.message);
        onAuthLostRef.current(reason.message);
        stop();
        setRefreshing(false);
        return;
      }
      setState('stale');
      setError(reason instanceof Error ? reason.message : 'Chưa cập nhật được snapshot hoạt động.');
      const delay = retryDelays[Math.min(retry.current, retryDelays.length - 1)];
      retry.current += 1;
      schedule(delay);
    } finally {
      if (mounted.current && generationAtStart === generation.current) {
        inFlight.current = false;
        abort.current = null;
        setRefreshing(false);
      }
    }
  }, [clearTimer, schedule, stop]);

  fetchRef.current = fetchNow;

  const refresh = useCallback(() => {
    void fetchNow(true);
  }, [fetchNow]);

  const markFresh = useCallback(() => {
    if (blocked.current) return;
    retry.current = 0;
    setError('');
    setState(current => current === 'error' ? current : 'ready');
  }, []);

  useEffect(() => {
    if (tokenRef.current !== token) {
      blocked.current = false;
      retry.current = 0;
    }
    enabledRef.current = enabled;
    pausedRef.current = paused;
    tokenRef.current = token;
    if (enabled && !paused && !blocked.current) schedule(0);
    else {
      stop();
      setRefreshing(false);
      setState(current => current === 'loading' ? 'idle' : current);
    }
  }, [enabled, paused, token, schedule, stop]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop();
    };
  }, [stop]);

  return { state, error, refreshing, refresh, markFresh };
}
