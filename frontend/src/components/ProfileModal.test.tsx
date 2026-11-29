import { useRef, useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ProfileModal } from './ProfileModal';
import type { HouseholdProfile } from '../types/air';
import { ApiError } from '../utils/api';
import { expectNoA11yViolations, healthFixture, profileFixture } from '../test/helpers';

function Harness({ onSave }: { onSave: (p: HouseholdProfile) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  return (
    <>
      <button ref={triggerRef} type="button" onClick={() => setOpen(true)}>
        Open settings
      </button>
      <ProfileModal
        open={open}
        profile={profileFixture}
        genai={healthFixture.genai}
        onSaveProfile={onSave}
        onClose={() => setOpen(false)}
        returnFocusRef={triggerRef}
      />
    </>
  );
}

async function openModal(onSave = vi.fn<(p: HouseholdProfile) => Promise<void>>().mockResolvedValue()) {
  const user = userEvent.setup();
  render(<Harness onSave={onSave} />);
  await user.click(screen.getByRole('button', { name: 'Open settings' }));
  return { user, onSave, dialog: screen.getByRole('dialog', { name: /household lifestyle/i }) };
}

describe('ProfileModal', () => {
  it('opens as a labelled modal dialog and moves focus inside', async () => {
    const { dialog } = await openModal();
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByLabelText('Household name')).toHaveFocus();
  });

  it('closes on Escape and returns focus to the trigger', async () => {
    const { user } = await openModal();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open settings' })).toHaveFocus();
  });

  it('traps focus with Tab and Shift+Tab', async () => {
    const { user } = await openModal();
    const close = screen.getByRole('button', { name: /close household settings/i });
    const save = screen.getByRole('button', { name: /save & tailor plan/i });

    save.focus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(save).toHaveFocus();
  });

  it('never asks for an API key', async () => {
    const { dialog } = await openModal();
    expect(dialog.querySelector('input[type="password"]')).toBeNull();
    expect(screen.getByText(/never stored in your browser/i)).toBeInTheDocument();
    expect(screen.getByText(/gemini-2\.5-flash/)).toBeInTheDocument();
  });

  it('exposes care flags as toggle buttons and saves the edited profile', async () => {
    const { user, onSave } = await openModal();
    const asthma = screen.getByRole('button', { name: 'Asthma / allergy' });
    expect(asthma).toHaveAttribute('aria-pressed', 'false');
    await user.click(asthma);
    expect(asthma).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: /save & tailor plan/i }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ has_asthma: true }));
  });

  it('shows the server error in an alert when saving fails', async () => {
    const onSave = vi.fn<(p: HouseholdProfile) => Promise<void>>().mockRejectedValue(new ApiError(429, 'rate_limited', 'x'));
    const { user } = await openModal(onSave);

    await user.click(screen.getByRole('button', { name: /save & tailor plan/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/too many requests/i);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('has no axe violations', async () => {
    const { dialog } = await openModal();
    await expectNoA11yViolations(dialog);
  });
});
