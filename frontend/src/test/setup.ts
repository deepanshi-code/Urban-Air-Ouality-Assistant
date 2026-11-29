import '@testing-library/jest-dom/vitest';
import { afterEach, vi } from 'vitest';
import { cleanup } from '@testing-library/react';
import { resetClientIdCache } from '../utils/clientId';

// jsdom has no canvas; axe probes it for icon-font heuristics. Returning null avoids noisy warnings.
HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  resetClientIdCache();
  try {
    window.localStorage.clear();
  } catch {
    // ignore
  }
});
