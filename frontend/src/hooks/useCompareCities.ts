import { useCallback } from 'react';
import type { CompareResponse } from '../types/air';
import { api } from '../utils/api';
import { useApiResource, type ApiResource } from './useApiResource';

/** Side-by-side AQI for the server's default winter-hotspot list. */
export function useCompareCities(): ApiResource<CompareResponse> {
  const fetcher = useCallback((signal: AbortSignal) => api.compareCities([], signal), []);
  return useApiResource(fetcher, 'Could not compare cities right now.');
}
