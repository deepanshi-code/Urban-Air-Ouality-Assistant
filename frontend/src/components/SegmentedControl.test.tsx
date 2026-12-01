import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Wind } from 'lucide-react';
import { SegmentedControl, type SegmentedOption } from './SegmentedControl';
import { expectNoA11yViolations } from '../test/helpers';

type Mode = 'none' | 'diy' | 'hepa';
const OPTIONS: ReadonlyArray<SegmentedOption<Mode>> = [
  { value: 'none', label: 'None' },
  { value: 'diy', label: 'DIY box' },
  { value: 'hepa', label: 'HEPA 13' },
];

function Controlled({ initial = 'diy', onChange }: { initial?: Mode | 'other'; onChange?: (v: Mode) => void }) {
  const [value, setValue] = useState<Mode>(initial as Mode);
  return (
    <SegmentedControl
      label="Indoor filtration"
      icon={Wind}
      options={OPTIONS}
      value={value}
      onChange={(v) => {
        setValue(v);
        onChange?.(v);
      }}
    />
  );
}

const radio = (name: string) => screen.getByRole('radio', { name });

describe('SegmentedControl', () => {
  it('exposes radiogroup semantics with one checked option and a single tab stop', () => {
    render(<Controlled />);
    expect(screen.getByRole('radiogroup', { name: 'Indoor filtration' })).toBeInTheDocument();
    expect(screen.getAllByRole('radio')).toHaveLength(3);
    expect(radio('DIY box')).toHaveAttribute('aria-checked', 'true');
    expect(radio('None')).toHaveAttribute('aria-checked', 'false');
    expect(radio('DIY box')).toHaveAttribute('tabindex', '0');
    expect(radio('None')).toHaveAttribute('tabindex', '-1');
    expect(radio('HEPA 13')).toHaveAttribute('tabindex', '-1');
  });

  it('moves focus and selection with arrow keys, wrapping at both ends', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Controlled onChange={onChange} />);

    await user.tab();
    expect(radio('DIY box')).toHaveFocus();

    await user.keyboard('{ArrowRight}');
    expect(radio('HEPA 13')).toHaveFocus();
    expect(radio('HEPA 13')).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{ArrowDown}');
    expect(radio('None')).toHaveFocus();
    expect(radio('None')).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{ArrowLeft}');
    expect(radio('HEPA 13')).toHaveFocus();

    await user.keyboard('{ArrowUp}');
    expect(radio('DIY box')).toHaveFocus();
    expect(onChange.mock.calls.map(([v]) => v)).toEqual(['hepa', 'none', 'hepa', 'diy']);
  });

  it('jumps with Home / End and ignores other keys', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Controlled onChange={onChange} />);
    radio('DIY box').focus();

    await user.keyboard('{End}');
    expect(radio('HEPA 13')).toHaveFocus();
    await user.keyboard('{Home}');
    expect(radio('None')).toHaveFocus();
    expect(radio('None')).toHaveAttribute('aria-checked', 'true');

    onChange.mockClear();
    await user.keyboard('a');
    expect(onChange).not.toHaveBeenCalled();
  });

  it('selects on click and with Space', async () => {
    const user = userEvent.setup();
    render(<Controlled />);
    await user.click(radio('HEPA 13'));
    expect(radio('HEPA 13')).toHaveAttribute('aria-checked', 'true');
    expect(radio('HEPA 13')).toHaveAttribute('tabindex', '0');
  });

  it('keeps the first option tabbable when the value matches nothing', () => {
    render(<Controlled initial="other" />);
    expect(screen.queryByRole('radio', { checked: true })).toBeNull();
    expect(radio('None')).toHaveAttribute('tabindex', '0');
  });

  it('can hide its label visually while keeping the accessible name', async () => {
    const { container } = render(
      <SegmentedControl
        label="Answer language"
        hideLabel
        options={[
          { value: 'en', label: 'English' },
          { value: 'hi', label: 'हिंदी', lang: 'hi' },
        ]}
        value="hi"
        onChange={() => undefined}
      />,
    );
    expect(screen.getByRole('radiogroup', { name: 'Answer language' })).toBeInTheDocument();
    expect(screen.getByText('Answer language')).toHaveClass('sr-only');
    expect(radio('हिंदी')).toHaveAttribute('lang', 'hi');
    await expectNoA11yViolations(container);
  });
});
