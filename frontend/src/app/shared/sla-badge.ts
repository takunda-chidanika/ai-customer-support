import { Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { SlaClock } from '../core/models';

/** Business time, e.g. 40m, 2h 10m, 37h. No "days": a working day is not 24 hours, so hours
 *  are the honest unit (the badge's tooltip says they are business hours). */
export function duration(minutes: number): string {
  const total = Math.round(Math.abs(minutes));
  const hours = Math.floor(total / 60);
  const mins = total % 60;
  if (!hours) return `${mins}m`;
  if (hours >= 10) return `${hours}h`;
  return mins ? `${hours}h ${mins}m` : `${hours}h`;
}

const LOOK: Record<SlaClock['state'], { icon: string; tone: string }> = {
  overdue: { icon: 'alarm', tone: 'danger' },
  at_risk: { icon: 'schedule', tone: 'attention' },
  on_track: { icon: 'timer', tone: 'muted' },
  met: { icon: 'check', tone: 'done' },
  breached: { icon: 'history', tone: 'late' },
};

/** SLA state as icon + words (never colour alone). Times are business time. */
@Component({
  selector: 'app-sla-badge',
  imports: [MatIconModule],
  template: `
    @if (clock(); as c) {
      <span class="badge sla-badge" [class]="'badge sla-badge badge-' + look().tone" [attr.title]="c.label + ' - business hours'">
        <mat-icon aria-hidden="true">{{ look().icon }}</mat-icon>{{ text() }}
      </span>
    } @else {
      <span class="sla-none">-</span>
    }
  `,
})
export class SlaBadge {
  readonly clock = input<SlaClock | null | undefined>(null);
  /** Prefix with the clock name, e.g. "Pickup: overdue 2h". */
  readonly showLabel = input(false);

  protected readonly look = computed(() => LOOK[this.clock()?.state ?? 'on_track']);
  protected readonly text = computed(() => {
    const c = this.clock();
    if (!c) return '';
    const left = duration(c.remaining_minutes);
    const words = {
      overdue: `Overdue ${left}`,
      at_risk: `At risk - ${left} left`,
      on_track: `Due in ${left}`,
      met: 'Met',
      breached: `Missed by ${left}`,
    }[c.state];
    return this.showLabel() ? `${c.label}: ${words.charAt(0).toLowerCase()}${words.slice(1)}` : words;
  });
}
