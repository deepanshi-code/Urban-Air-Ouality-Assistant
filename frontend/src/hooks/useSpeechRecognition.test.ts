import { describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { getSpeechRecognition, useSpeechRecognition } from './useSpeechRecognition';
import { FakeRecognition, installSpeechMock } from '../test/helpers';
import type { SpeechWindow } from '../types/speech';

function setup(lang = 'en-IN') {
  const onTranscript = vi.fn<(text: string) => void>();
  const utils = renderHook((props: { lang: string }) => useSpeechRecognition({ lang: props.lang, onTranscript }), {
    initialProps: { lang },
  });
  return { onTranscript, ...utils };
}

describe('useSpeechRecognition', () => {
  it('returns null when the browser has no Web Speech API', () => {
    expect(getSpeechRecognition()).toBeNull();
    const { result } = setup();
    expect(result.current).toBeNull();
  });

  it.each(['SpeechRecognition', 'webkitSpeechRecognition'] as const)('detects window.%s', (name) => {
    const speech = installSpeechMock(name);
    expect(getSpeechRecognition()).toBe(speech.Ctor);
  });

  it('starts listening with the requested language and streams the transcript', () => {
    const speech = installSpeechMock();
    const { result, onTranscript } = setup('hi-IN');
    expect(result.current?.listening).toBe(false);

    act(() => result.current?.start());
    const rec = speech.last();
    expect(rec.start).toHaveBeenCalledTimes(1);
    expect(rec.lang).toBe('hi-IN');
    expect(rec.interimResults).toBe(true);
    expect(rec.continuous).toBe(false);
    expect(result.current?.listening).toBe(true);

    act(() => rec.emitResult([' namaste ', 'dilli ']));
    expect(onTranscript).toHaveBeenLastCalledWith('namaste dilli');
  });

  it('stops on request and when the engine ends by itself', () => {
    const speech = installSpeechMock();
    const { result } = setup();

    act(() => result.current?.start());
    act(() => result.current?.stop());
    expect(speech.last().stop).toHaveBeenCalled();
    expect(result.current?.listening).toBe(false);

    act(() => result.current?.start());
    act(() => speech.last().onend?.());
    expect(result.current?.listening).toBe(false);
  });

  it('aborts an active session before starting a new one', () => {
    const speech = installSpeechMock();
    const { result } = setup();
    act(() => result.current?.start());
    const first = speech.last();
    act(() => result.current?.start());
    expect(first.abort).toHaveBeenCalled();
    expect(speech.instances).toHaveLength(2);
    expect(result.current?.listening).toBe(true);
  });

  it('maps recognition errors to friendly messages and ignores user aborts', () => {
    const speech = installSpeechMock();
    const { result } = setup();

    act(() => result.current?.start());
    act(() => speech.last().emitError('not-allowed'));
    expect(result.current?.error).toBe('Microphone permission was denied.');
    expect(result.current?.listening).toBe(false);

    act(() => result.current?.start());
    expect(result.current?.error).toBeNull();
    act(() => speech.last().emitError('network'));
    expect(result.current?.error).toBe('Voice input stopped unexpectedly.');

    act(() => result.current?.start());
    act(() => speech.last().emitError('aborted'));
    expect(result.current?.error).toBeNull();
  });

  it('reports when the engine refuses to start', () => {
    class BusyRecognition extends FakeRecognition {
      start = vi.fn(() => {
        throw new DOMException('busy', 'InvalidStateError');
      });
    }
    (window as unknown as SpeechWindow).webkitSpeechRecognition = BusyRecognition;
    const { result } = setup();
    act(() => result.current?.start());
    expect(result.current?.listening).toBe(false);
    expect(result.current?.error).toBe('Voice input could not start.');
  });

  it('aborts the session on unmount', () => {
    const speech = installSpeechMock();
    const { result, unmount } = setup();
    act(() => result.current?.start());
    unmount();
    expect(speech.last().abort).toHaveBeenCalled();
  });
});
