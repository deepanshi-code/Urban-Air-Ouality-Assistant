import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Inbox } from 'lucide-react';
import { EmptyState, Stat } from './ui';
import { expectNoA11yViolations } from '../test/helpers';

describe('EmptyState', () => {
  it('shows one line of guidance with a decorative icon and an optional action', async () => {
    const onAction = vi.fn();
    const { container } = render(
      <EmptyState
        icon={Inbox}
        message="Nothing here yet."
        action={
          <button type="button" onClick={onAction}>
            Add one
          </button>
        }
      />,
    );
    expect(screen.getByText('Nothing here yet.')).toBeInTheDocument();
    expect(container.querySelector('svg')?.closest('[aria-hidden="true"]')).not.toBeNull();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Add one' }));
    expect(onAction).toHaveBeenCalledOnce();
    await expectNoA11yViolations(container);
  });

  it('renders without an action', () => {
    render(<EmptyState icon={Inbox} message="Empty." />);
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('Stat', () => {
  it('adds thousands separators to numeric values and leaves nodes untouched', () => {
    render(
      <dl>
        <Stat label="CO" value={1450} unit="µg/m³" />
        <Stat label="Custom" value={<span>−12%</span>} />
      </dl>,
    );
    expect(screen.getByText('1,450')).toBeInTheDocument();
    expect(screen.getByText('−12%')).toBeInTheDocument();
  });
});
