import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CommunityTracker } from './CommunityTracker';
import { validateReport } from './validateReport';
import { LIMITS, REPORT_TYPES } from '../../constants';
import { ApiError, type NewCommunityReport } from '../../utils/api';
import type { CommunityReport } from '../../types/air';
import { expectNoA11yViolations, trackerFixture } from '../../test/helpers';

const reports: CommunityReport[] = [
  {
    id: 1,
    city: 'New Delhi',
    neighborhood: 'Lodhi Garden',
    report_type: 'Clean-Air Pocket',
    severity: 'Low',
    description: 'Shaded and calm.',
    author: 'Asha',
    upvotes: 3,
    created_at: '09:00',
  },
];

function setup(onAddReport = vi.fn<(p: NewCommunityReport) => Promise<void>>().mockResolvedValue()) {
  const onUpvote = vi.fn<(id: number) => Promise<void>>().mockResolvedValue();
  const user = userEvent.setup();
  const utils = render(
    <CommunityTracker
      city="New Delhi"
      tracker={trackerFixture}
      reports={reports}
      onAddReport={onAddReport}
      onUpvote={onUpvote}
    />,
  );
  return { user, onAddReport, onUpvote, ...utils };
}

describe('CommunityTracker form', () => {
  it('labels every field and applies contract length limits', () => {
    setup();
    expect(screen.getByLabelText(/neighborhood or street/i)).toHaveAttribute('maxLength', String(LIMITS.reportNeighborhood));
    expect(screen.getByLabelText(/your name/i)).toHaveAttribute('maxLength', String(LIMITS.reportAuthor));
    const description = screen.getByLabelText(/description/i);
    expect(description).toHaveAttribute('maxLength', String(LIMITS.reportDescription));
    expect(description).toHaveAttribute('aria-required', 'true');

    const typeOptions = Array.from((screen.getByLabelText('Report type') as HTMLSelectElement).options).map((o) => o.value);
    expect(typeOptions).toEqual([...REPORT_TYPES]);
    const severityOptions = Array.from((screen.getByLabelText('Severity') as HTMLSelectElement).options).map((o) => o.value);
    expect(severityOptions).toEqual(['High', 'Medium', 'Low']);
  });

  it('blocks empty submissions with described, focused errors', async () => {
    const { user, onAddReport } = setup();

    await user.click(screen.getByRole('button', { name: /post to new delhi/i }));

    const hood = screen.getByLabelText(/neighborhood or street/i);
    expect(hood).toHaveAttribute('aria-invalid', 'true');
    expect(hood).toHaveAccessibleDescription(/enter a neighborhood/i);
    expect(hood).toHaveFocus();
    expect(screen.getByLabelText(/description/i)).toHaveAccessibleDescription(/describe what nearby families/i);
    expect(onAddReport).not.toHaveBeenCalled();
  });

  it('submits a trimmed, typed payload and resets the form', async () => {
    const { user, onAddReport } = setup();

    await user.type(screen.getByLabelText(/neighborhood or street/i), '  Ring Road  ');
    await user.selectOptions(screen.getByLabelText('Report type'), 'Construction Dust');
    await user.selectOptions(screen.getByLabelText('Severity'), 'Medium');
    await user.type(screen.getByLabelText(/description/i), 'Dust clouds near flyover');
    await user.click(screen.getByRole('button', { name: /post to new delhi/i }));

    await waitFor(() =>
      expect(onAddReport).toHaveBeenCalledWith({
        city: 'New Delhi',
        neighborhood: 'Ring Road',
        report_type: 'Construction Dust',
        severity: 'Medium',
        description: 'Dust clouds near flyover',
        author: 'Local Resident',
      }),
    );
    expect(screen.getByLabelText(/neighborhood or street/i)).toHaveValue('');
    expect(screen.getByRole('status')).toHaveTextContent(/report posted/i);
  });

  it('shows server errors in an alert', async () => {
    const failing = vi
      .fn<(p: NewCommunityReport) => Promise<void>>()
      .mockRejectedValue(new ApiError(422, 'validation_error', 'Neighborhood is too long.'));
    const { user } = setup(failing);

    await user.type(screen.getByLabelText(/neighborhood or street/i), 'X');
    await user.type(screen.getByLabelText(/description/i), 'Y');
    await user.click(screen.getByRole('button', { name: /post to new delhi/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Neighborhood is too long.');
  });

  it('shows severity as text, not colour alone, and upvotes', async () => {
    const { user, onUpvote } = setup();
    expect(screen.getByText('Clean-Air Pocket · Low')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /helpful \(3\)/i }));
    expect(onUpvote).toHaveBeenCalledWith(1);
  });

  it('validateReport enforces the contract limits', () => {
    expect(validateReport('a'.repeat(81), 'ok').neighborhood).toMatch(/80/);
    expect(validateReport('ok', 'a'.repeat(401)).description).toMatch(/400/);
    expect(validateReport('ok', 'ok')).toEqual({});
  });

  it('has no axe violations', async () => {
    const { container } = setup();
    await expectNoA11yViolations(container);
  });
});
