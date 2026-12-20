import { Backpack, Bike, CookingPot, ShoppingBag, Wind, type LucideIcon } from 'lucide-react';
import type { PlanActivityId, PlanActivityRequest } from '../../types/air';

export interface PlanActivityMeta {
  id: PlanActivityId;
  label: string;
  /** Default clock window, as the backend uses it (shown in the "Usual time" option). */
  usual: string;
  icon: LucideIcon;
}

/** The activities the planner accepts, in display order (mirrors backend/services/planner.py). */
export const PLAN_ACTIVITIES: ReadonlyArray<PlanActivityMeta> = [
  { id: 'school_run', label: 'School run', usual: '07:00–09:30', icon: Backpack },
  { id: 'exercise', label: 'Outdoor exercise', usual: '06:00–21:00', icon: Bike },
  { id: 'errands', label: 'Errands', usual: '09:00–20:00', icon: ShoppingBag },
  { id: 'ventilate', label: 'Air out the home', usual: 'any time', icon: Wind },
  { id: 'cooking', label: 'Cooking', usual: '17:00–21:00', icon: CookingPot },
];

export const PLAN_ACTIVITY_BY_ID = Object.fromEntries(PLAN_ACTIVITIES.map((a) => [a.id, a])) as Record<
  PlanActivityId,
  PlanActivityMeta
>;

/** Preferred-time presets offered per activity; `usual` sends no window (the activity's default). */
export const TIME_PRESETS = [
  { value: 'usual', label: 'Usual time', window: undefined },
  { value: 'morning', label: 'Morning (06–11)', window: [6, 11] },
  { value: 'midday', label: 'Midday (11–15)', window: [11, 15] },
  { value: 'afternoon', label: 'Afternoon (15–18)', window: [15, 18] },
  { value: 'evening', label: 'Evening (18–22)', window: [18, 22] },
] as const satisfies ReadonlyArray<{ value: string; label: string; window: readonly [number, number] | undefined }>;

export type TimePreset = (typeof TIME_PRESETS)[number]['value'];

export interface ActivitySelection {
  enabled: boolean;
  time: TimePreset;
}

export type PlanSelection = Record<PlanActivityId, ActivitySelection>;

/** Out of the box: the outdoor errands, exercise and airing out; school run and cooking are opt-in. */
export const DEFAULT_SELECTION: PlanSelection = {
  school_run: { enabled: false, time: 'usual' },
  exercise: { enabled: true, time: 'usual' },
  errands: { enabled: true, time: 'usual' },
  ventilate: { enabled: true, time: 'usual' },
  cooking: { enabled: false, time: 'usual' },
};

/** Request payload: every activity with its enabled flag, plus a window only when one was chosen. */
export function toPlanRequest(selection: PlanSelection): PlanActivityRequest[] {
  return PLAN_ACTIVITIES.map(({ id }) => {
    const { enabled, time } = selection[id];
    const preset = TIME_PRESETS.find((p) => p.value === time);
    return preset?.window ? { id, enabled, window: [preset.window[0], preset.window[1]] } : { id, enabled };
  });
}
