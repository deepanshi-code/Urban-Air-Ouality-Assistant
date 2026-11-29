import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Bot, Compass, Leaf } from 'lucide-react';
import { TabNav, type TabItem } from './TabNav';

type Id = 'a' | 'b' | 'c';
const TABS: TabItem<Id>[] = [
  { id: 'a', label: 'Alpha', icon: Compass },
  { id: 'b', label: 'Beta', icon: Bot },
  { id: 'c', label: 'Gamma', icon: Leaf },
];

function Harness() {
  const [active, setActive] = useState<Id>('a');
  return <TabNav tabs={TABS} activeId={active} onChange={setActive} label="Sections" idPrefix="t" />;
}

describe('TabNav', () => {
  it('renders a labelled tablist with roving tabindex', () => {
    render(<Harness />);
    expect(screen.getByRole('tablist', { name: 'Sections' })).toBeInTheDocument();
    const [a, b] = screen.getAllByRole('tab');
    expect(a).toHaveAttribute('aria-selected', 'true');
    expect(a).toHaveAttribute('tabindex', '0');
    expect(a).toHaveAttribute('aria-controls', 't-panel-a');
    expect(b).toHaveAttribute('tabindex', '-1');
  });

  it('supports Arrow, Home and End keys with wrapping', async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const tab = (name: string) => screen.getByRole('tab', { name });

    await user.tab();
    expect(tab('Alpha')).toHaveFocus();

    await user.keyboard('{ArrowRight}');
    expect(tab('Beta')).toHaveFocus();
    expect(tab('Beta')).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{End}');
    expect(tab('Gamma')).toHaveFocus();

    await user.keyboard('{ArrowRight}');
    expect(tab('Alpha')).toHaveFocus();

    await user.keyboard('{ArrowLeft}');
    expect(tab('Gamma')).toHaveFocus();

    await user.keyboard('{Home}');
    expect(tab('Alpha')).toHaveAttribute('aria-selected', 'true');
    expect(tab('Gamma')).toHaveAttribute('tabindex', '-1');
  });
});
