import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { AppFooter, METHODS_URL } from './AppFooter';
import { expectNoA11yViolations, healthFixture } from '../../test/helpers';

describe('AppFooter', () => {
  it('links the data sources and the methods document, opening each in a new tab', async () => {
    const { container } = render(<AppFooter genai={null} />);
    const footer = screen.getByRole('contentinfo');

    const methods = within(footer).getByRole('link', { name: /methods & assumptions/i });
    expect(methods).toHaveAttribute('href', METHODS_URL);
    expect(methods).toHaveAttribute('target', '_blank');
    expect(methods).toHaveAttribute('rel', expect.stringContaining('noreferrer'));
    expect(METHODS_URL).toMatch(/docs\/ASSUMPTIONS\.md$/);

    const sources = within(footer).getByRole('heading', { name: 'Data sources' });
    expect(sources).toBeInTheDocument();
    expect(within(footer).getByRole('link', { name: /open-meteo/i })).toHaveAttribute('href', expect.stringContaining('open-meteo.com'));
    expect(within(footer).getAllByRole('link')).toHaveLength(4);
    expect(footer).toHaveTextContent(/not a substitute for medical advice/i);
    expect(footer).not.toHaveTextContent(/gemini/i);
    await expectNoA11yViolations(container);
  });

  it('credits Gemini only when it is enabled', () => {
    render(<AppFooter genai={{ ...healthFixture.genai, enabled: true, model: 'gemini-test' }} />);
    expect(screen.getByRole('contentinfo')).toHaveTextContent('Conversational AI by Google Gemini (gemini-test).');
  });
});
