import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ImpactTracker } from './ImpactTracker';
import { ReportFeed } from './ReportFeed';
import type { CommunityReport } from '../../types/air';
import { ApiError } from '../../utils/api';
import { expectNoA11yViolations, trackerFixture } from '../../test/helpers';

const base: CommunityReport = {
  id: 1,
  city: 'New Delhi',
  neighborhood: 'Ring Road',
  report_type: 'Traffic Bottleneck',
  severity: 'High',
  description: 'Idling trucks.',
  author: 'Asha',
  upvotes: 2,
  created_at: '08:00',
};

describe('ReportFeed', () => {
  it('colours severity badges and always names the severity in text', () => {
    render(
      <ReportFeed
        city="New Delhi"
        onUpvote={vi.fn()}
        reports={[
          base,
          { ...base, id: 2, severity: 'Medium', neighborhood: 'Sector 14' },
          { ...base, id: 3, severity: 'Low', neighborhood: 'Lodhi' },
        ]}
      />,
    );
    expect(screen.getByText('Traffic Bottleneck · High')).toHaveClass('text-aqi-unhealthy');
    expect(screen.getByText('Traffic Bottleneck · Medium')).toHaveClass('text-aqi-usg');
    expect(screen.getByText('Traffic Bottleneck · Low')).toHaveClass('text-aqi-good');
    expect(screen.getByText('3 active reports')).toBeInTheDocument();
  });

  it('shows report times as a readable local date with a machine-readable datetime', () => {
    render(<ReportFeed city="New Delhi" reports={[{ ...base, created_at: '2026-12-20 15:24' }]} onUpvote={vi.fn()} />);
    const time = screen.getByText('20 Dec, 15:24');
    expect(time.tagName).toBe('TIME');
    expect(time).toHaveAttribute('datetime', '2026-12-20T15:24');
  });

  it('shows an empty state for a city without reports', () => {
    render(<ReportFeed city="Seoul" reports={[]} onUpvote={vi.fn()} />);
    expect(screen.getByText(/no reports yet for seoul/i)).toBeInTheDocument();
    expect(screen.getByText('0 active reports')).toBeInTheDocument();
  });

  it('shows vote failures next to the feed and clears them on the next attempt', async () => {
    const onUpvote = vi
      .fn<(id: number) => Promise<void>>()
      .mockRejectedValueOnce(new ApiError(429, 'rate_limited', 'slow down'))
      .mockResolvedValueOnce();
    const user = userEvent.setup();
    render(<ReportFeed city="New Delhi" reports={[base]} onUpvote={onUpvote} />);

    const vote = screen.getByRole('button', { name: /helpful \(2\): upvote report from ring road/i });
    await user.click(vote);
    expect(await screen.findByRole('alert')).toHaveTextContent(/too many requests/i);
    expect(screen.getByText('1 active report')).toBeInTheDocument();

    await user.click(vote);
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('ImpactTracker', () => {
  it('summarises totals and lists recent actions', async () => {
    const { container } = render(
      <ImpactTracker
        tracker={{
          ...trackerFixture,
          recent_logs: [
            {
              id: 1,
              action_id: 'hepa',
              title: 'Bedroom HEPA',
              category: 'Indoor Air Quality Hack',
              city: 'New Delhi',
              pm25_saved_ugm3: 60,
              co2_saved_kg: 0,
              completed_date: '2026-12-01',
              created_at: '09:00',
            },
          ],
        }}
      />,
    );
    const section = screen.getByRole('region', { name: 'Family clean-air impact' });
    expect(within(section).getByText('2-day streak', { exact: false })).toBeInTheDocument();
    expect(within(section).getByText('Bedroom HEPA')).toBeInTheDocument();
    expect(within(section).getByText('−60 µg/m³')).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it('prompts to log actions when there are none', () => {
    render(<ImpactTracker tracker={trackerFixture} />);
    expect(screen.getByText(/check off actions/i)).toBeInTheDocument();
    // Without a navigation callback the empty state offers no dead-end button.
    expect(screen.queryByRole('button', { name: 'Browse routines' })).toBeNull();
  });

  it('offers a shortcut to the routines tab from the empty state', async () => {
    const onOpenRoutines = vi.fn();
    render(<ImpactTracker tracker={trackerFixture} onOpenRoutines={onOpenRoutines} />);
    await userEvent.setup().click(screen.getByRole('button', { name: 'Browse routines' }));
    expect(onOpenRoutines).toHaveBeenCalledOnce();
  });

  it('says there is no streak yet instead of "0-day streak"', () => {
    render(<ImpactTracker tracker={{ ...trackerFixture, streak_days: 0 }} />);
    expect(screen.getByText('No streak yet', { exact: false })).toBeInTheDocument();
    expect(screen.queryByText(/0-day streak/)).toBeNull();
  });

  it('formats the log time and large totals', () => {
    render(
      <ImpactTracker
        tracker={{
          ...trackerFixture,
          total_pm25_avoided_ugm3: 12500,
          recent_logs: [
            {
              id: 7,
              action_id: 'mask',
              title: 'N95 outdoors',
              category: 'Low-Emission Daily Routine',
              city: 'Lahore',
              pm25_saved_ugm3: 1200,
              co2_saved_kg: 0,
              completed_date: '2026-12-01',
              created_at: '09:05',
            },
          ],
        }}
      />,
    );
    expect(screen.getByText('12,500')).toBeInTheDocument();
    expect(screen.getByText('Lahore · 1 Dec, 09:05')).toBeInTheDocument();
    expect(screen.getByText('−1,200 µg/m³')).toBeInTheDocument();
  });
});
