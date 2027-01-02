// @vitest-environment jsdom
/** The "Disagree?" button and form (Phase 292). The Threat Check side is in ThreatCheckSolution.test.tsx. */
import { useRef, useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DisagreeButton, DisagreeForm } from '@/components/train/DisagreeReport';
import { TooltipProvider } from '@/components/ui/tooltip';
import { useBoardNavigationInput } from '@/hooks/useBoardNavigationInput';
import type { DisagreeReason, DisagreeReportData } from '@/types/disagreeReport';

afterEach(cleanup);

const REASONS: DisagreeReason[] = ['critical_guess_wrong', 'move_good_enough', 'other'];

function Strip({ report, onSubmit }: Pick<Parameters<typeof DisagreeForm>[0], 'report' | 'onSubmit'>) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  return (
    <TooltipProvider>
      <DisagreeButton isReported={report !== null} onClick={() => setOpen(true)} ref={buttonRef} isCompact />
      <DisagreeForm
        title="Disagree with move 10?"
        reasons={REASONS}
        report={report}
        onSubmit={onSubmit}
        open={open}
        onOpenChange={setOpen}
        buttonRef={buttonRef}
      />
    </TooltipProvider>
  );
}

function show(report: DisagreeReportData | null = null) {
  const onSubmit = vi.fn<(report: DisagreeReportData) => Promise<void>>().mockResolvedValue(undefined);
  render(<Strip report={report} onSubmit={onSubmit} />);
  return onSubmit;
}

const send = (): HTMLButtonElement => screen.getByTestId<HTMLButtonElement>('disagree-btn-send');

describe('DisagreeReport', () => {
  it('offers only the given reasons', () => {
    show();
    fireEvent.click(screen.getByRole('button', { name: 'Disagree with the grading?' }));
    const group = screen.getByRole('group', { name: 'Reason' });
    expect([...group.querySelectorAll('button')].map((button) => button.textContent)).toEqual([
      'The critical move answer is wrong',
      'My move was good enough',
      'Other',
    ]);
    expect(screen.getByTestId('disagree-dialog').textContent).toContain('Your points stay as they are.');
  });

  it('sends "Other" only with a comment, the other reasons without one', async () => {
    const onSubmit = show();
    fireEvent.click(screen.getByTestId('btn-disagree'));
    expect(send().disabled).toBe(true);
    fireEvent.click(screen.getByTestId('disagree-reason-other'));
    expect(send().disabled).toBe(true);
    fireEvent.change(screen.getByTestId('disagree-comment'), { target: { value: '   ' } });
    expect(send().disabled).toBe(true);
    fireEvent.click(screen.getByTestId('disagree-reason-move-good-enough'));
    expect(send().disabled).toBe(false);
    fireEvent.click(screen.getByTestId('disagree-reason-other'));
    fireEvent.change(screen.getByTestId('disagree-comment'), { target: { value: ' Board was flipped. ' } });
    await act(async () => fireEvent.click(send()));
    expect(onSubmit).toHaveBeenCalledExactlyOnceWith({ reason: 'other', comment: 'Board was flipped.' });
    expect(screen.queryByTestId('disagree-dialog')).toBeNull();
  });

  it('opens on the stored report, not on what was typed and cancelled', () => {
    show({ reason: 'move_good_enough', comment: 'stored' });
    fireEvent.click(screen.getByTestId('btn-disagree'));
    fireEvent.change(screen.getByTestId('disagree-comment'), { target: { value: 'typed' } });
    fireEvent.click(screen.getByTestId('disagree-btn-cancel'));
    fireEvent.click(screen.getByTestId('btn-disagree'));
    expect(screen.getByTestId<HTMLTextAreaElement>('disagree-comment').value).toBe('stored');
  });

  it('marks a turn that was reported', () => {
    show({ reason: 'move_good_enough', comment: null });
    expect(screen.getByRole('button', { name: 'Reported. Change your report' })).toBeTruthy();
    expect(screen.getByTestId('disagree-reported-mark')).toBeTruthy();
  });

  it('keeps the arrow keys off the board while the form is open (review finding)', () => {
    const goForward = vi.fn();
    function Page() {
      const board = useRef<HTMLDivElement>(null);
      useBoardNavigationInput({ containerRefs: [board], goBack: vi.fn(), goForward, goHome: vi.fn() });
      return <div ref={board} />;
    }
    render(<Page />);
    show();
    fireEvent.keyDown(document.body, { key: 'ArrowRight' });
    expect(goForward).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId('btn-disagree'));
    fireEvent.keyDown(screen.getByTestId('disagree-reason-other'), { key: 'ArrowRight' });
    expect(goForward).toHaveBeenCalledTimes(1);
  });

  it('returns the focus to the button (review finding)', async () => {
    show();
    fireEvent.click(screen.getByTestId('btn-disagree'));
    fireEvent.click(screen.getByTestId('disagree-btn-cancel'));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId('btn-disagree')));
  });
});
