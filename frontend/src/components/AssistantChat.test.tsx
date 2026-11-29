import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AssistantChat } from './AssistantChat';
import { LIMITS } from '../constants';
import {
  airDataFixture,
  expectNoA11yViolations,
  healthFixture,
  jsonResponse,
  mockFetch,
  profileFixture,
  requestBody,
} from '../test/helpers';

const reply = {
  engine: 'gemini-2.5-flash',
  headline: 'Tonight’s plan',
  reply: 'Close windows before **20:00**.',
  impact_cards: [{ label: 'Dose cut', value: '-40%' }],
  suggested_followups: ['What about tomorrow?'],
};

function renderChat() {
  const user = userEvent.setup();
  render(<AssistantChat airData={airDataFixture} profile={profileFixture} genai={healthFixture.genai} />);
  return { user, input: screen.getByLabelText(/message the air quality assistant/i) };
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
    expect(body).not.toHaveProperty('air_data');
    expect(body).not.toHaveProperty('gemini_api_key');
    expect(body.history).toEqual([expect.objectContaining({ role: 'assistant' })]);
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

  it('has no axe violations', async () => {
    mockFetch({});
    const { container } = render(
      <AssistantChat airData={airDataFixture} profile={profileFixture} genai={null} />,
    );
    expect(screen.getByText('Local ML + NLG')).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });
});
