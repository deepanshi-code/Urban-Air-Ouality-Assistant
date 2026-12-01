import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RecommendationsHub } from './RecommendationsHub';
import type { RecommendationItem } from '../types/air';
import { expectNoA11yViolations, recsFixture } from '../test/helpers';

const base = recsFixture.recommendations[0];
const items: RecommendationItem[] = [
  base,
  { ...base, id: 'metro', category: 'Low-Emission Daily Routine', title: 'Take the metro', short_label: 'Metro commute' },
  { ...base, id: 'induction', category: 'Sustainable Alternative', title: 'Cook on induction', short_label: 'Induction' },
];

function setup(completedIds: string[] = []) {
  const onToggleDone = vi.fn<(item: RecommendationItem) => void>();
  const user = userEvent.setup();
  const utils = render(<RecommendationsHub recommendations={items} completedIds={completedIds} onToggleDone={onToggleDone} />);
  return { user, onToggleDone, ...utils };
}

describe('RecommendationsHub', () => {
  it('filters by category with pressed-state buttons', async () => {
    const { user } = setup();
    expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(3);

    await user.click(screen.getByRole('button', { name: 'Sustainable Alternative' }));
    expect(screen.getByRole('button', { name: 'Sustainable Alternative' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(['Cook on induction']);

    await user.click(screen.getByRole('button', { name: 'All' }));
    expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(3);
  });

  it('marks actions done and shows completed state as text', async () => {
    const { user, onToggleDone } = setup(['metro']);
    expect(screen.getByRole('button', { name: 'Done: Metro commute' })).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByRole('button', { name: 'Mark done: Bedroom HEPA' }));
    expect(onToggleDone).toHaveBeenCalledWith(items[0]);
  });

  it('expands and collapses the science and steps', async () => {
    const { user } = setup();
    const toggles = screen.getAllByRole('button', { expanded: true });
    expect(toggles).toHaveLength(1);
    expect(toggles[0]).toHaveTextContent(/hide science/i);

    await user.click(toggles[0]);
    expect(toggles[0]).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryAllByRole('button', { expanded: true })).toHaveLength(0);

    const closed = screen.getAllByRole('button', { name: /why it works/i });
    await user.click(closed[1]);
    expect(closed[1]).toHaveAttribute('aria-expanded', 'true');
  });

  it('has no axe violations', async () => {
    const { container } = setup(['hepa']);
    await expectNoA11yViolations(container);
  });
});
