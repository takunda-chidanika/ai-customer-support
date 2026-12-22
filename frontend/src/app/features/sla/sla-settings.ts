import { DatePipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { ApiService } from '../../core/api.service';
import { errorMessage } from '../../core/errors';
import { Holiday, SlaClockName, SlaRules } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';

const CLOCKS: { key: SlaClockName; label: string; explain: string }[] = [
  {
    key: 'first_response',
    label: 'First response',
    explain: 'From the customer’s first email to the first reply, from the assistant or a colleague.',
  },
  {
    key: 'pickup',
    label: 'Escalation pickup',
    explain: 'From the moment a ticket is escalated until a colleague replies or closes it.',
  },
  {
    key: 'close',
    label: 'Time to close',
    explain: 'From the customer’s first email until a colleague closes the ticket.',
  },
];
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

interface Duration {
  hours: number;
  minutes: number;
}
interface DayRow {
  weekday: number;
  name: string;
  open: boolean;
  opens: string;
  closes: string;
}
interface Override extends Duration {
  clock: SlaClockName;
  section: string;
}

/** Admins set the SLA targets, the working week and public holidays. */
@Component({
  selector: 'app-sla-settings',
  imports: [
    DatePipe, FormsModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatInputModule,
    MatProgressBarModule, MatSelectModule, MatSlideToggleModule, PageHeader,
  ],
  template: `
    <app-page-header
      kicker="Admin"
      title="SLA rules"
      subtitle="How fast customers should hear from us. Every clock counts business hours only."
    >
      <button mat-flat-button (click)="save()" [disabled]="saving() || !dirty() || !valid()">
        <mat-icon>save</mat-icon>{{ saving() ? 'Saving...' : 'Save rules' }}
      </button>
    </app-page-header>

    @if (loading()) {
      <mat-progress-bar mode="indeterminate" />
    } @else {
      <div class="sla-page">
        <section class="card cut sla-card">
          <h2>Targets</h2>
          <p class="subtitle">The default applies to every topic without its own target.</p>
          @for (clock of clocks; track clock.key) {
            <div class="target-row">
              <div class="target-text">
                <p class="strong">{{ clock.label }}</p>
                <p class="subtitle">{{ clock.explain }}</p>
              </div>
              <div class="duration">
                <mat-form-field appearance="outline" subscriptSizing="dynamic">
                  <mat-label>Hours</mat-label>
                  <input matInput type="number" min="0" [(ngModel)]="defaults[clock.key].hours" (ngModelChange)="touch()" />
                </mat-form-field>
                <mat-form-field appearance="outline" subscriptSizing="dynamic">
                  <mat-label>Minutes</mat-label>
                  <input matInput type="number" min="0" max="59" [(ngModel)]="defaults[clock.key].minutes" (ngModelChange)="touch()" />
                </mat-form-field>
              </div>
            </div>
          }

          <h3>Topic overrides</h3>
          <p class="subtitle">A stricter or looser target for one topic, e.g. payments.</p>
          @for (row of overrides(); track $index) {
            <div class="override-row">
              <mat-form-field appearance="outline" subscriptSizing="dynamic">
                <mat-label>Topic</mat-label>
                <mat-select [(ngModel)]="row.section" (ngModelChange)="touch()">
                  @for (section of sections(); track section) {
                    <mat-option [value]="section">{{ section }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <mat-form-field appearance="outline" subscriptSizing="dynamic">
                <mat-label>Clock</mat-label>
                <mat-select [(ngModel)]="row.clock" (ngModelChange)="touch()">
                  @for (clock of clocks; track clock.key) {
                    <mat-option [value]="clock.key">{{ clock.label }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
                <mat-label>Hours</mat-label>
                <input matInput type="number" min="0" [(ngModel)]="row.hours" (ngModelChange)="touch()" />
              </mat-form-field>
              <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
                <mat-label>Minutes</mat-label>
                <input matInput type="number" min="0" max="59" [(ngModel)]="row.minutes" (ngModelChange)="touch()" />
              </mat-form-field>
              <button mat-button class="btn-danger-text" (click)="removeOverride($index)">
                <mat-icon>delete</mat-icon>Remove
              </button>
            </div>
          } @empty {
            <p class="empty-line">No topic overrides. Every topic uses the defaults.</p>
          }
          <button mat-stroked-button (click)="addOverride()"><mat-icon>add</mat-icon>Add topic override</button>

          <h3>At-risk warning</h3>
          <div class="target-row">
            <p class="subtitle target-text">
              Flag a ticket as at risk, and ring the bell, once this share of its target is used.
            </p>
            <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
              <mat-label>Percent</mat-label>
              <input matInput type="number" min="10" max="99" [(ngModel)]="atRisk" (ngModelChange)="touch()" />
              <span matTextSuffix>%</span>
            </mat-form-field>
          </div>
          <h3>Auto-close</h3>
          <div class="target-row">
            <p class="subtitle target-text">
              Close answered tickets when the customer hasn't replied for this many days, and text them
              if we have their number. 0 = never. Escalated tickets never close on their own.
            </p>
            <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
              <mat-label>Days</mat-label>
              <input matInput type="number" min="0" max="90" [(ngModel)]="autoCloseDays" (ngModelChange)="touch()" />
              <span matTextSuffix>days</span>
            </mat-form-field>
          </div>
          <h3>Assignment</h3>
          <div class="target-row">
            <p class="subtitle target-text">
              Give every escalated ticket to the least busy agent, online agents first.
            </p>
            <mat-slide-toggle [(ngModel)]="autoAssign" (ngModelChange)="touch()">Auto-assign</mat-slide-toggle>
          </div>
          <div class="target-row">
            <p class="subtitle target-text">
              Remind the assigned agent when they haven't been on the dashboard and nobody has answered
              after this long.
            </p>
            <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
              <mat-label>Remind after</mat-label>
              <input matInput type="number" min="5" max="240" [(ngModel)]="remindAfter" (ngModelChange)="touch()" />
              <span matTextSuffix>min</span>
            </mat-form-field>
          </div>
          <div class="target-row">
            <p class="subtitle target-text">
              Then move the ticket to the next agent if it is still waiting this long after the reminder.
              0 = never.
            </p>
            <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
              <mat-label>Reassign after</mat-label>
              <input matInput type="number" min="0" max="480" [(ngModel)]="reassignAfter" (ngModelChange)="touch()" />
              <span matTextSuffix>min</span>
            </mat-form-field>
          </div>
          @if (!valid()) {
            <p class="form-error">{{ problem() }}</p>
          }
        </section>

        <section class="card cut sla-card">
          <h2>Business hours</h2>
          <p class="subtitle">Harare time. Closed days and hours outside these times don't count.</p>
          @for (day of week(); track day.weekday) {
            <div class="day-row">
              <mat-slide-toggle [(ngModel)]="day.open" (ngModelChange)="touch()">{{ day.name }}</mat-slide-toggle>
              @if (day.open) {
                <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
                  <mat-label>Opens</mat-label>
                  <input matInput type="time" [(ngModel)]="day.opens" (ngModelChange)="touch()" />
                </mat-form-field>
                <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
                  <mat-label>Closes</mat-label>
                  <input matInput type="time" [(ngModel)]="day.closes" (ngModelChange)="touch()" />
                </mat-form-field>
              } @else {
                <span class="subtitle">Closed</span>
              }
            </div>
          }

          <h2 class="gap-top">Public holidays</h2>
          <p class="subtitle">Closed all day. Added and removed straight away.</p>
          <div class="holiday-add">
            <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
              <mat-label>Date</mat-label>
              <input matInput type="date" [(ngModel)]="newDay" />
            </mat-form-field>
            <mat-form-field appearance="outline" subscriptSizing="dynamic">
              <mat-label>Name</mat-label>
              <input matInput maxlength="80" [(ngModel)]="newName" />
            </mat-form-field>
            <button mat-stroked-button (click)="addHoliday()" [disabled]="!newDay || !newName.trim()">
              <mat-icon>add</mat-icon>Add
            </button>
          </div>
          <div class="table-scroll chart-table">
            <table>
              <thead><tr><th>Date</th><th>Holiday</th><th class="num"></th></tr></thead>
              <tbody>
                @for (holiday of holidays(); track holiday.day) {
                  <tr [class.past]="holiday.day < today">
                    <td>{{ holiday.day | date: 'EEE d MMM y' }}</td>
                    <td>{{ holiday.name }}</td>
                    <td class="num">
                      <button mat-button class="btn-danger-text" (click)="removeHoliday(holiday)">
                        <mat-icon>delete</mat-icon>Remove
                      </button>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="3" class="no-data">No public holidays.</td></tr>
                }
              </tbody>
            </table>
          </div>
        </section>
      </div>
    }
  `,
})
export class SlaSettings implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);

  protected readonly clocks = CLOCKS;
  protected readonly today = new Date().toISOString().slice(0, 10);
  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly dirty = signal(false);
  protected readonly sections = signal<string[]>([]);
  protected readonly week = signal<DayRow[]>([]);
  protected readonly overrides = signal<Override[]>([]);
  protected readonly holidays = signal<Holiday[]>([]);
  private readonly version = signal(0);
  protected defaults: Record<SlaClockName, Duration> = {
    first_response: { hours: 0, minutes: 30 },
    pickup: { hours: 4, minutes: 0 },
    close: { hours: 16, minutes: 0 },
  };
  protected atRisk = 75;
  protected autoCloseDays = 7;
  protected autoAssign = true;
  protected remindAfter = 15;
  protected reassignAfter = 30;
  protected newDay = '';
  protected newName = '';

  protected readonly problem = computed(() => {
    this.version();
    for (const clock of CLOCKS) if (toMinutes(this.defaults[clock.key]) <= 0) return `${clock.label} needs a target.`;
    const seen = new Set<string>();
    for (const row of this.overrides()) {
      if (!row.section) return 'Pick a topic for every override.';
      if (toMinutes(row) <= 0) return 'Every override needs a target.';
      const key = `${row.clock}/${row.section}`;
      if (seen.has(key)) return 'A topic can have only one target per clock.';
      seen.add(key);
    }
    const open = this.week().filter((d) => d.open);
    if (!open.length) return 'Open at least one day a week.';
    if (open.some((d) => !d.opens || !d.closes || d.opens >= d.closes)) return 'Opening time must be before closing time.';
    if (!(this.atRisk >= 10 && this.atRisk <= 99)) return 'The at-risk warning must be between 10 and 99 %.';
    if (!(Number.isInteger(Number(this.autoCloseDays)) && this.autoCloseDays >= 0 && this.autoCloseDays <= 90)) {
      return 'Auto-close must be a whole number of days from 0 to 90.';
    }
    if (!(Number.isInteger(Number(this.remindAfter)) && this.remindAfter >= 5 && this.remindAfter <= 240)) {
      return 'Remind after must be a whole number of minutes from 5 to 240.';
    }
    if (!(Number.isInteger(Number(this.reassignAfter)) && this.reassignAfter >= 0 && this.reassignAfter <= 480)) {
      return 'Reassign after must be a whole number of minutes from 0 to 480.';
    }
    return '';
  });
  protected readonly valid = computed(() => !this.problem());

  ngOnInit(): void {
    this.api.slaRules().subscribe({
      next: (rules) => {
        this.fill(rules);
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load the SLA rules'));
        this.loading.set(false);
      },
    });
  }

  touch(): void {
    this.dirty.set(true);
    this.version.update((v) => v + 1);
  }

  addOverride(): void {
    this.overrides.update((rows) => [...rows, { clock: 'pickup', section: '', hours: 2, minutes: 0 }]);
    this.touch();
  }

  removeOverride(index: number): void {
    this.overrides.update((rows) => rows.filter((_, i) => i !== index));
    this.touch();
  }

  save(): void {
    if (!this.valid()) return;
    this.saving.set(true);
    const targets = [
      ...CLOCKS.map((c) => ({ clock: c.key, section: null, minutes: toMinutes(this.defaults[c.key]) })),
      ...this.overrides().map((o) => ({ clock: o.clock, section: o.section, minutes: toMinutes(o) })),
    ];
    const business_hours = this.week()
      .filter((d) => d.open)
      .map((d) => ({ weekday: d.weekday, opens: d.opens, closes: d.closes }));
    this.api.saveSlaRules({
      at_risk_percent: Number(this.atRisk), auto_close_days: Number(this.autoCloseDays),
      auto_assign: this.autoAssign, remind_after_minutes: Number(this.remindAfter),
      reassign_after_minutes: Number(this.reassignAfter), business_hours, targets,
    }).subscribe({
      next: (rules) => {
        this.fill(rules);
        this.saving.set(false);
        this.notify.success('SLA rules saved. Tickets use them straight away.');
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not save the SLA rules'));
        this.saving.set(false);
      },
    });
  }

  addHoliday(): void {
    this.api.addHoliday(this.newDay, this.newName.trim()).subscribe({
      next: (added) => {
        this.holidays.update((list) => [...list, added].sort((a, b) => a.day.localeCompare(b.day)));
        this.newDay = '';
        this.newName = '';
        this.notify.success(`${added.name} added`);
      },
      error: (error) => this.notify.error(errorMessage(error, 'Could not add the holiday')),
    });
  }

  removeHoliday(holiday: Holiday): void {
    this.api.deleteHoliday(holiday.day).subscribe({
      next: () => {
        this.holidays.update((list) => list.filter((h) => h.day !== holiday.day));
        this.notify.success(`${holiday.name} removed`);
      },
      error: (error) => this.notify.error(errorMessage(error, 'Could not remove the holiday')),
    });
  }

  private fill(rules: SlaRules): void {
    this.sections.set(rules.sections);
    this.holidays.set(rules.holidays);
    this.atRisk = rules.at_risk_percent;
    this.autoCloseDays = rules.auto_close_days;
    this.autoAssign = rules.auto_assign;
    this.remindAfter = rules.remind_after_minutes;
    this.reassignAfter = rules.reassign_after_minutes;
    for (const target of rules.targets) {
      if (target.section === null) this.defaults[target.clock] = toDuration(target.minutes);
    }
    this.overrides.set(
      rules.targets
        .filter((t) => t.section !== null)
        .map((t) => ({ clock: t.clock, section: t.section as string, ...toDuration(t.minutes) })),
    );
    const hours = new Map(rules.business_hours.map((h) => [h.weekday, h]));
    this.week.set(
      DAYS.map((name, i) => {
        const h = hours.get(i + 1);
        return { weekday: i + 1, name, open: !!h, opens: h?.opens.slice(0, 5) ?? '08:00', closes: h?.closes.slice(0, 5) ?? '17:00' };
      }),
    );
    this.dirty.set(false);
    this.version.update((v) => v + 1);
  }
}

function toMinutes(d: Duration): number {
  return Math.round((Number(d.hours) || 0) * 60 + (Number(d.minutes) || 0));
}

function toDuration(minutes: number): Duration {
  return { hours: Math.floor(minutes / 60), minutes: minutes % 60 };
}
