import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AddToCalendarButton } from './AddToCalendarButton';
import { expectNoA11yViolations } from '../../test/helpers';

const win = { start_label: '22:00', end_label: '01:00', avg_pm25: 40, avg_aqi: 75 };

describe('AddToCalendarButton', () => {
  const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  afterEach(() => {
    URL.createObjectURL = original.create;
    URL.revokeObjectURL = original.revoke;
  });

  it('downloads an .ics for the window and announces it', async () => {
    const blobs: Blob[] = [];
    URL.createObjectURL = vi.fn((blob: Blob) => {
      blobs.push(blob);
      return 'blob:ics';
    });
    URL.revokeObjectURL = vi.fn();
    const filenames: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      filenames.push(this.download);
    });
    const user = userEvent.setup();
    const { container } = render(<AddToCalendarButton city="New Delhi" window={win} />);

    await user.click(screen.getByRole('button', { name: 'Add to calendar' }));

    expect(filenames).toEqual(['clean-air-window-new-delhi.ics']);
    const content = await blobs[0].text();
    expect(content).toContain('SUMMARY:Ventilate home — clean-air window\r\n');
    expect(content).toMatch(/DTSTART:\d{8}T220000\r\n/);
    expect(screen.getByRole('status')).toHaveTextContent('Calendar event for 22:00–01:00 downloaded.');
    await expectNoA11yViolations(container);
  });

  it('renders nothing when the window labels cannot be parsed', () => {
    const { container } = render(<AddToCalendarButton city="X" window={{ ...win, start_label: 'n/a' }} />);
    expect(container).toBeEmptyDOMElement();
  });
});
