import { describe, expect, it } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AssistantChat } from './AssistantChat';
import { LIMITS, LANGUAGE_STORAGE_KEY } from '../../constants';
import { useLanguage } from '../../hooks/useLanguage';
import type { GenAIStatus } from '../../types/air';
import {
  airDataFixture,
  expectNoA11yViolations,
  healthFixture,
  installSpeechMock,
  jsonResponse,
  mockFetch,
  profileFixture,
  requestBody,
} from '../../test/helpers';

const reply = {
  engine: 'gemini-2.5-flash',
  headline: 'Tonight’s plan',
  reply: 'Close windows before **20:00**.',
  impact_cards: [{ label: 'Dose cut', value: '-40%' }],
  suggested_followups: ['What about tomorrow?'],
};

/** Mirrors App: language state lives above the chat and is persisted by useLanguage. */
function Harness({ genai }: { genai: GenAIStatus | null }) {
  const [language, setLanguage] = useLanguage();
  return (
    <AssistantChat
      airData={airDataFixture}
      profile={profileFixture}
      genai={genai}
      language={language}
      onLanguageChange={setLanguage}
    />
  );
}

function renderChat(genai: GenAIStatus | null = healthFixture.genai) {
  const user = userEvent.setup();
  const utils = render(<Harness genai={genai} />);
  return { user, input: screen.getByLabelText(/message the air quality assistant/i), ...utils };
}

describe('AssistantChat', () => {
  it('sends the message and renders the reply inside the live log', async () => {
    const fetchMock = mockFetch({ 'POST /api/chat': reply });
    const { user, input } = renderChat();

    await user.type(input, '  Is it safe to jog?  ');
    await user.click(screen.getByRole('button', { name: /ask ai: send message/i }));

    const log = screen.getByRole('log', { name: 'Conversation' });
    expect(log).toHaveAttribute('aria-live', 'polite');
    expect(await within(log).findByText('Tonight’s plan')).toBeInTheDocument();
    expect(within(log).getByText('Is it safe to jog?')).toBeInTheDocument();
    expect(within(log).getByText('20:00').tagName).toBe('STRONG');
    expect(input).toHaveValue('');

    const body = requestBody(fetchMock, 0) as Record<string, unknown>;
    expect(body.message).toBe('Is it safe to jog?');
    expect(body.location).toEqual({ city: 'New Delhi', lat: 28.61, lon: 77.2, country: 'India' });
    expect(body.language).toBe('en');
    expect(body).not.toHaveProperty('air_data');
    expect(body).not.toHaveProperty('gemini_api_key');
    expect(body.history).toEqual([expect.objectContaining({ role: 'assistant' })]);
  });

  it('sends follow-up chips as new messages', async () => {
    const fetchMock = mockFetch({ 'POST /api/chat': reply });
    const { user } = renderChat();

    await user.click(screen.getAllByRole('button', { name: /complete smog survival briefing/i })[0]);
    await user.click(await screen.findByRole('button', { name: /what about tomorrow/i }));

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect((requestBody(fetchMock, 1) as { message: string }).message).toBe('What about tomorrow?');
  });

  it('persists the answer language and sends it with the next message', async () => {
    const fetchMock = mockFetch({ 'POST /api/chat': reply });
    const { user, input, unmount } = renderChat();

    const group = screen.getByRole('radiogroup', { name: 'Answer language' });
    const hindi = within(group).getByRole('radio', { name: 'हिंदी' });
    expect(within(group).getByRole('radio', { name: 'English' })).toHaveAttribute('aria-checked', 'true');

    await user.click(hindi);
    expect(hindi).toHaveAttribute('aria-checked', 'true');
    expect(hindi).toHaveAttribute('lang', 'hi');
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hi');

    await user.type(input, 'Namaste');
    await user.click(screen.getByRole('button', { name: /ask ai: send message/i }));
    await screen.findByText('Tonight’s plan');
    expect((requestBody(fetchMock, 0) as { language: string }).language).toBe('hi');

    unmount();
    renderChat();
    expect(screen.getByRole('radio', { name: 'हिंदी' })).toHaveAttribute('aria-checked', 'true');
  });

  it('notes when a Hindi question was answered in English by the local engine', async () => {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi');
    mockFetch({ 'POST /api/chat': { ...reply, engine: 'Local Atmospheric AI Engine (ML + Grounded NLG)' } });
    const { user, input } = renderChat();
    await user.type(input, 'Namaste');
    await user.click(screen.getByRole('button', { name: /ask ai: send message/i }));
    await screen.findByText('Tonight’s plan');
    expect(screen.getByRole('note')).toHaveTextContent('Hindi answers need Gemini');
  });

  it('shows no language note when Gemini answered the Hindi question', async () => {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi');
    mockFetch({ 'POST /api/chat': reply });
    const { user, input } = renderChat();
    await user.type(input, 'Namaste');
    await user.click(screen.getByRole('button', { name: /ask ai: send message/i }));
    await screen.findByText('Tonight’s plan');
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('enforces the maximum message length', async () => {
    mockFetch({});
    const { user, input } = renderChat();
    expect(input).toHaveAttribute('maxLength', String(LIMITS.chatMessage));

    await user.click(input);
    await user.paste('a'.repeat(LIMITS.chatMessage + 50));

    expect((input as HTMLInputElement).value).toHaveLength(LIMITS.chatMessage);
    expect(screen.getByText(`0 of ${LIMITS.chatMessage} characters remaining`)).toBeInTheDocument();
  });

  it('disables send for blank input', () => {
    mockFetch({});
    renderChat();
    expect(screen.getByRole('button', { name: /ask ai: send message/i })).toBeDisabled();
  });

  it('shows a friendly alert when rate limited', async () => {
    mockFetch({
      'POST /api/chat': () => jsonResponse({ error: { code: 'rate_limited', message: 'Rate limit' } }, 429),
    });
    const { user } = renderChat();

    await user.click(screen.getAllByRole('button', { name: /complete smog survival briefing/i })[0]);

    expect(await screen.findByRole('alert')).toHaveTextContent(/too many requests/i);
  });

  it('renders no mic button when speech recognition is unsupported', () => {
    mockFetch({});
    renderChat();
    expect(screen.queryByRole('button', { name: /voice input/i })).not.toBeInTheDocument();
  });

  it('fills the input from voice input in the selected language', async () => {
    mockFetch({});
    const speech = installSpeechMock();
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi');
    const { user, input } = renderChat();

    const mic = screen.getByRole('button', { name: 'Start voice input' });
    expect(mic).toHaveAttribute('aria-pressed', 'false');
    await user.click(mic);

    const stop = screen.getByRole('button', { name: 'Stop voice input' });
    expect(stop).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Listening…')).toBeInTheDocument();
    expect(speech.last().lang).toBe('hi-IN');

    act(() => speech.last().emitResult(['aaj ', 'hawa kaisi hai']));
    expect(input).toHaveValue('aaj hawa kaisi hai');

    act(() => speech.last().emitResult(['x'.repeat(LIMITS.chatMessage + 10)]));
    expect((input as HTMLInputElement).value).toHaveLength(LIMITS.chatMessage);

    await user.click(stop);
    expect(speech.last().stop).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Start voice input' })).toBeInTheDocument();
  });

  it('has no axe violations', async () => {
    mockFetch({});
    installSpeechMock();
    const { container } = renderChat(null);
    expect(screen.getByText('Local ML + NLG')).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });
});
