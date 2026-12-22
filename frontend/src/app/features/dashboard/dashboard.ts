import { DatePipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import type { EChartsCoreOption } from 'echarts/core';
import { NgxEchartsDirective } from 'ngx-echarts';
import { ApiService } from '../../core/api.service';
import { errorMessage } from '../../core/errors';
import { Analytics } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';
import { SlaBadge } from '../../shared/sla-badge';
import { barList, lineChart, movingAverage, rollingRate, SERIES } from './charts';

interface ChartCard {
  key: string;
  title: string;
  subtitle: string;
  wide?: boolean;
  options: EChartsCoreOption;
  /** The same numbers as a table (for screen readers, and to read exact values). */
  table: { head: string[]; rows: (string | number)[][] };
  empty?: string;
}

const cell = (value: number | null | undefined, unit = '') => (value === null || value === undefined ? '-' : `${value}${unit}`);

@Component({
  selector: 'app-dashboard',
  imports: [
    DatePipe, RouterLink, MatButtonModule, MatButtonToggleModule, MatIconModule, MatProgressBarModule,
    NgxEchartsDirective, PageHeader, SlaBadge,
  ],
  template: `
    <app-page-header kicker="Insights" title="Dashboard" subtitle="How the assistant and the team are doing, and where it's heading.">
      <mat-button-toggle-group
        [value]="days()"
        (change)="setDays($event.value)"
        aria-label="Period"
        class="period"
        hideSingleSelectionIndicator
      >
        <mat-button-toggle [value]="7">7 days</mat-button-toggle>
        <mat-button-toggle [value]="30">30 days</mat-button-toggle>
        <mat-button-toggle [value]="90">90 days</mat-button-toggle>
      </mat-button-toggle-group>
    </app-page-header>

    @if (loading()) {
      <mat-progress-bar mode="indeterminate" />
    }

    @if (data(); as d) {
      <section class="kpis" aria-label="Key numbers">
        <div class="kpi card cut">
          <p class="label">Conversations</p>
          <p class="kpi-value">{{ d.kpis.tickets }}</p>
          <p class="kpi-note">{{ d.kpis.real_tickets }} tickets, {{ d.kpis.enquiries }} enquiries</p>
        </div>
        <div class="kpi card cut">
          <p class="label">Answered by AI</p>
          <p class="kpi-value">{{ percent(d.kpis.answered_by_ai) }}<span>%</span></p>
          <p class="kpi-note">{{ d.kpis.answered_by_ai }} tickets with no person needed</p>
        </div>
        <div class="kpi card cut">
          <p class="label">SLA met</p>
          <p class="kpi-value">{{ d.sla.met_percent ?? '-' }}@if (d.sla.met_percent !== null) {<span>%</span>}</p>
          <p class="kpi-note">{{ d.sla.breached }} targets missed in this period</p>
        </div>
        <a class="kpi card cut" routerLink="/tickets" [class.kpi-danger-on]="d.sla.overdue_now > 0">
          <p class="label">Overdue now</p>
          <p class="kpi-value">{{ d.sla.overdue_now }}</p>
          <p class="kpi-note">{{ d.sla.at_risk_now }} more at risk, of {{ d.kpis.open_escalations }} open escalations</p>
        </a>
        <div class="kpi card cut">
          <p class="label">Needed a person</p>
          <p class="kpi-value">{{ percent(d.kpis.needed_person) }}<span>%</span></p>
          <p class="kpi-note">{{ d.kpis.needed_person }} escalated or closed by a colleague</p>
        </div>
        <div class="kpi card cut">
          <p class="label">First response</p>
          <p class="kpi-value">{{ minutes(d.kpis.median_first_response_minutes) }}</p>
          <p class="kpi-note">median time to the first reply</p>
        </div>
        <div class="kpi card cut">
          <p class="label">Pickup time</p>
          <p class="kpi-value">{{ d.sla.median_pickup_hours === null ? '-' : d.sla.median_pickup_hours + ' h' }}</p>
          <p class="kpi-note">median, business hours, escalation to a colleague</p>
        </div>
        <div class="kpi card cut">
          <p class="label">Failed emails</p>
          <p class="kpi-value">{{ d.kpis.failed_events }}</p>
          <p class="kpi-note">could not be processed</p>
        </div>
      </section>

      <div class="chart-grid">
        @for (chart of charts(); track chart.key) {
          <section class="card chart-card" [class.chart-wide]="chart.wide">
            <div class="chart-head">
              <div>
                <h2>{{ chart.title }}</h2>
                <p class="subtitle">{{ chart.subtitle }}</p>
              </div>
              <button mat-button (click)="toggleTable(chart.key)" [attr.aria-pressed]="table(chart.key)">
                <mat-icon>{{ table(chart.key) ? 'show_chart' : 'table_rows' }}</mat-icon>{{ table(chart.key) ? 'Chart' : 'Table' }}
              </button>
            </div>
            @if (table(chart.key)) {
              <div class="table-scroll chart-table">
                <table>
                  <thead><tr>@for (h of chart.table.head; track $index) {<th>{{ h }}</th>}</tr></thead>
                  <tbody>
                    @for (row of chart.table.rows; track $index) {
                      <tr>@for (c of row; track $index) {<td>{{ c }}</td>}</tr>
                    } @empty {
                      <tr><td [attr.colspan]="chart.table.head.length" class="no-data">Nothing in this period.</td></tr>
                    }
                  </tbody>
                </table>
              </div>
            } @else if (chart.empty) {
              <p class="empty">{{ chart.empty }}</p>
            } @else {
              <div echarts class="chart" [class.chart-tall]="chart.wide" [options]="chart.options" [autoResize]="true"></div>
            }
          </section>
        }
      </div>

      <section class="card table-card attention">
        <div class="chart-head">
          <div>
            <h2>Needs attention</h2>
            <p class="subtitle">Open escalations, most overdue first. SLA times are business hours.</p>
          </div>
          <a mat-button routerLink="/tickets">All tickets<mat-icon iconPositionEnd>arrow_forward</mat-icon></a>
        </div>
        <div class="table-scroll chart-table">
          <table>
            <thead><tr><th>Ticket</th><th>Customer</th><th>Topic</th><th>Proposed action</th><th>Escalated</th><th>SLA</th></tr></thead>
            <tbody>
              @for (row of d.needs_attention; track row.id) {
                <tr class="row-link" [routerLink]="['/tickets', row.id]" tabindex="0">
                  <td class="strong">#{{ row.id }} {{ row.subject || '(no subject)' }}</td>
                  <td>{{ row.customer_email }}</td>
                  <td>{{ row.category ?? '-' }}</td>
                  <td class="mono">{{ row.proposed_action ?? '-' }}</td>
                  <td class="nowrap">{{ row.escalated_at | date: 'd MMM, HH:mm' }}</td>
                  <td><app-sla-badge [clock]="row.sla" /></td>
                </tr>
              } @empty {
                <tr><td colspan="6" class="no-data">Nothing is waiting. Nice work.</td></tr>
              }
            </tbody>
          </table>
        </div>
      </section>
    }
  `,
})
export class Dashboard implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);

  protected readonly days = signal(30);
  protected readonly loading = signal(true);
  protected readonly data = signal<Analytics | null>(null);
  private readonly tables = signal<Set<string>>(new Set());

  protected readonly charts = computed<ChartCard[]>(() => {
    const d = this.data();
    if (!d) return [];
    const weekly = d.trend.bucket === 'week';
    const points = d.trend.points;
    const labels = points.map((p) => this.label(p.bucket, weekly));
    const fullLabels = points.map((p) => (weekly ? `Week of ${this.label(p.bucket, false)}` : p.bucket));
    // A week of days, or a month of weeks: enough to smooth noise, short enough to follow turns.
    const window = weekly ? 4 : 7;
    const avgName = weekly ? '4-week average' : '7-day average';
    const per = weekly ? 'week' : 'day';
    const period = weekly ? 'Week' : 'Day';

    const volume = points.map((p) => p.tickets);
    const volumeAvg = movingAverage(volume, window);
    const aiShare = points.map((p) => p.ai_share);
    const first = points.map((p) => p.median_first_response_minutes);
    const pickup = points.map((p) => p.median_pickup_hours);
    const close = points.map((p) => p.median_close_hours);
    const rolling = (clock: 'first_response' | 'pickup' | 'close') =>
      rollingRate(points.map((p) => p.sla_counts[clock]), window);
    const slaFirst = rolling('first_response');
    const slaPickup = rolling('pickup');
    const slaClose = rolling('close');
    const hasAny = (values: (number | null)[]) => values.some((v) => v !== null);
    const hour = (h: number) => `${String(h).padStart(2, '0')}:00`;

    return [
      {
        key: 'volume',
        title: 'Ticket volume',
        subtitle: `New tickets per ${per}, with the ${avgName} as the trendline.`,
        wide: true,
        options: lineChart(labels, [
          { name: 'Tickets', data: volume, color: SERIES[0], area: true },
          { name: avgName, data: volumeAvg, color: SERIES[0], trend: true },
        ]),
        table: {
          head: [period, 'Tickets', avgName, 'Answered by AI', 'Needed a person'],
          rows: points.map((p, i) => [fullLabels[i], p.tickets, cell(volumeAvg[i]), p.answered_by_ai, p.needed_person]),
        },
      },
      {
        key: 'ai',
        title: 'Answered by AI',
        subtitle: `Share of each ${per}'s tickets the assistant handled alone.`,
        options: lineChart(
          labels,
          [
            { name: 'Answered by AI', data: aiShare, color: SERIES[2] },
            { name: avgName, data: movingAverage(aiShare, window), color: SERIES[2], trend: true },
          ],
          { unit: '%', max: 100 },
        ),
        table: { head: [period, 'Answered by AI'], rows: points.map((p, i) => [fullLabels[i], cell(p.ai_share, '%')]) },
        empty: hasAny(aiShare) ? undefined : 'No tickets in this period.',
      },
      {
        key: 'sla',
        title: 'SLA compliance',
        subtitle: `Share of finished clocks that met their target, over the last ${weekly ? '4 weeks' : '7 days'} at each point.`,
        options: lineChart(
          labels,
          [
            { name: 'First response', data: slaFirst, color: SERIES[0] },
            { name: 'Pickup', data: slaPickup, color: SERIES[1] },
            { name: 'Close', data: slaClose, color: SERIES[2] },
          ],
          { unit: '%', max: 100 },
        ),
        table: {
          head: [period, 'First response', 'Pickup', 'Close', 'Finished in this ' + per],
          rows: points.map((p, i) => [
            fullLabels[i],
            cell(slaFirst[i], '%'),
            cell(slaPickup[i], '%'),
            cell(slaClose[i], '%'),
            p.sla_counts.first_response.finished + p.sla_counts.pickup.finished + p.sla_counts.close.finished,
          ]),
        },
        empty: hasAny(slaFirst) || hasAny(slaPickup) || hasAny(slaClose) ? undefined : 'No finished SLA clocks in this period.',
      },
      {
        key: 'first',
        title: 'First response time',
        subtitle: 'Median minutes from the customer’s email to the first reply.',
        options: lineChart(
          labels,
          [
            { name: 'Median first response', data: first, color: SERIES[0] },
            { name: avgName, data: movingAverage(first, window), color: SERIES[0], trend: true },
          ],
          { unit: ' min' },
        ),
        table: { head: [period, 'Median first response'], rows: points.map((p, i) => [fullLabels[i], cell(p.median_first_response_minutes, ' min')]) },
        empty: hasAny(first) ? undefined : 'No replies in this period.',
      },
      {
        key: 'people',
        title: 'Pickup and close times',
        subtitle: 'Median business hours for tickets that needed a colleague.',
        options: lineChart(
          labels,
          [
            { name: 'Pickup', data: pickup, color: SERIES[1] },
            { name: 'Close', data: close, color: SERIES[3] },
          ],
          { unit: ' h' },
        ),
        table: {
          head: [period, 'Median pickup', 'Median close'],
          rows: points.map((p, i) => [fullLabels[i], cell(p.median_pickup_hours, ' h'), cell(p.median_close_hours, ' h')]),
        },
        empty: hasAny(pickup) || hasAny(close) ? undefined : 'No escalations were picked up in this period.',
      },
      {
        key: 'hourly',
        title: 'When customers write',
        subtitle: 'Customer emails by hour of day, Harare time.',
        options: lineChart(
          d.hourly.map((h) => hour(h.hour)),
          [{ name: 'Customer emails', data: d.hourly.map((h) => h.emails), color: SERIES[0], area: true }],
        ),
        table: { head: ['Hour', 'Emails'], rows: d.hourly.map((h) => [hour(h.hour), h.emails]) },
      },
      {
        key: 'topics',
        title: 'By topic',
        subtitle: 'Section the email was about.',
        options: barList(d.by_category),
        table: { head: ['Topic', 'Tickets'], rows: d.by_category.map((r) => [r.name, r.value]) },
        empty: d.by_category.length ? undefined : 'No tickets in this period.',
      },
      {
        key: 'channels',
        title: 'By channel',
        subtitle: 'Where customers wrote from.',
        options: barList(d.by_channel.map((r) => ({ ...r, name: r.name === 'whatsapp' ? 'WhatsApp' : 'Email' }))),
        table: { head: ['Channel', 'Tickets'], rows: d.by_channel.map((r) => [r.name === 'whatsapp' ? 'WhatsApp' : 'Email', r.value]) },
        empty: d.by_channel.length ? undefined : 'No tickets in this period.',
      },
      {
        key: 'actions',
        title: 'Proposed actions',
        subtitle: 'What escalations asked a colleague to do.',
        options: barList(d.proposed_actions, SERIES[1]),
        table: { head: ['Action', 'Tickets'], rows: d.proposed_actions.map((r) => [r.name, r.value]) },
        empty: d.proposed_actions.length ? undefined : 'No proposed actions in this period.',
      },
    ];
  });

  ngOnInit(): void {
    this.load();
  }

  setDays(days: number): void {
    this.days.set(days);
    this.load();
  }

  table(key: string): boolean {
    return this.tables().has(key);
  }

  toggleTable(key: string): void {
    this.tables.update((set) => {
      const next = new Set(set);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  percent(count: number): number {
    const total = this.data()?.kpis.tickets ?? 0;
    return total ? Math.round((count / total) * 100) : 0;
  }

  minutes(value: number | null): string {
    if (value === null) return '-';
    return value < 60 ? `${Math.round(value * 10) / 10} min` : `${Math.round(value / 6) / 10} h`;
  }

  private label(iso: string, weekly: boolean): string {
    const text = new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
    return weekly ? `w/c ${text}` : text;
  }

  private load(): void {
    this.loading.set(true);
    this.api.analytics(this.days()).subscribe({
      next: (data) => {
        this.data.set(data);
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load the dashboard'));
        this.loading.set(false);
      },
    });
  }
}
