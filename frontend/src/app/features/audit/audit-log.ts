import { DatePipe, KeyValuePipe } from '@angular/common';
import { Component, viewChild, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { Router, RouterLink } from '@angular/router';
import { Subject, debounceTime } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { errorMessage } from '../../core/errors';
import { AuditEntry, AuditPage } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';
import { StatCards } from '../../shared/stat-cards';
import { TableSearch } from '../../shared/table-search';

const ACTIONS = [
  { value: 'auth', label: 'Logins and logouts' },
  { value: 'auth.login_failed', label: 'Failed logins' },
  { value: 'ticket', label: 'Tickets (all)' },
  { value: 'ticket.replied', label: 'Replies by colleagues' },
  { value: 'ticket.closed', label: 'Tickets closed' },
  { value: 'ticket.reopened', label: 'Tickets reopened' },
  { value: 'ticket.escalated', label: 'Escalations by the assistant' },
  { value: 'ticket.ai_replied', label: 'Replies by the assistant' },
  { value: 'kb', label: 'Knowledge base changes' },
  { value: 'user', label: 'User changes' },
  { value: 'sla', label: 'SLA rule changes' },
  { value: 'inbox', label: 'Manual inbox checks' },
  { value: 'email.failed', label: 'Failed emails' },
];

/** Who did what, when. Read only: the database refuses edits and deletes. */
@Component({
  selector: 'app-audit-log',
  imports: [
    DatePipe, KeyValuePipe, FormsModule, RouterLink, MatButtonModule, MatFormFieldModule,
    MatIconModule, MatInputModule, MatPaginatorModule, MatProgressBarModule, MatSelectModule,
    PageHeader, StatCards, TableSearch,
  ],
  template: `
    <app-page-header
      kicker="Admin"
      title="Audit log"
      subtitle="Every change made in the dashboard, and what the assistant did. It can't be edited or deleted."
    />
    <app-stat-cards page="audit" />

    <section class="card table-card">
      <div class="table-toolbar audit-filters">
        @if (entityType()) {
          <span class="badge badge-muted">
            {{ entityType() === 'kb_entry' ? 'Entry' : 'Ticket' }} #{{ entityId() }}
            <button mat-icon-button class="chip-clear" (click)="clearEntity()" aria-label="Show every record">
              <mat-icon>close</mat-icon>
            </button>
          </span>
        }
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Action</mat-label>
          <mat-select [(ngModel)]="action" (ngModelChange)="reload()">
            <mat-option [value]="''">All actions</mat-option>
            @for (a of actions; track a.value) {
              <mat-option [value]="a.value">{{ a.label }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Who</mat-label>
          <mat-select [(ngModel)]="actor" (ngModelChange)="reload()">
            <mat-option [value]="''">Everyone</mat-option>
            @for (a of actors(); track a.actor_label) {
              @if (a.actor_id !== null) {
                <mat-option [value]="a.actor_id">{{ a.actor_label }}</mat-option>
              }
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
          <mat-label>From</mat-label>
          <input matInput type="date" [(ngModel)]="from" (ngModelChange)="reload()" />
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic" class="short">
          <mat-label>To</mat-label>
          <input matInput type="date" [(ngModel)]="to" (ngModelChange)="reload()" />
        </mat-form-field>
        <app-table-search placeholder="Search the log" (search)="typed.next($event)" />
      </div>
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      }
      <div class="table-scroll chart-table audit-table">
        <table>
          <thead>
            <tr><th>When</th><th>Who</th><th>Action</th><th>What happened</th><th class="num"></th></tr>
          </thead>
          <tbody>
            @for (row of page().items; track row.id) {
              <tr class="row-link" tabindex="0" (click)="toggle(row.id)" (keydown.enter)="toggle(row.id)"
                  [attr.aria-expanded]="open() === row.id">
                <td class="nowrap">{{ row.at | date: 'd MMM y, HH:mm:ss' }}</td>
                <td>
                  @if (row.actor_label === 'system') {
                    <span class="badge badge-muted">Assistant</span>
                  } @else {
                    {{ row.actor_label }}
                  }
                </td>
                <td class="mono nowrap">{{ row.action }}</td>
                <td>
                  {{ row.summary }}
                  @if (link(row); as l) {
                    <a [routerLink]="l" (click)="$event.stopPropagation()" class="audit-open">Open</a>
                  }
                </td>
                <td class="num"><mat-icon>{{ open() === row.id ? 'expand_less' : 'expand_more' }}</mat-icon></td>
              </tr>
              @if (open() === row.id) {
                <tr class="audit-detail">
                  <td colspan="5">
                    <dl>
                      @if (row.ip) {
                        <dt>From IP</dt><dd>{{ row.ip }}</dd>
                      }
                      @for (change of (row.changes ?? {}) | keyvalue; track change.key) {
                        <dt>{{ change.key }}</dt>
                        <dd>
                          @if (isDiff(change.value)) {
                            <span class="diff-before">{{ show(change.value.before) }}</span>
                            <mat-icon class="diff-arrow">arrow_forward</mat-icon>
                            <span class="diff-after">{{ show(change.value.after) }}</span>
                          } @else {
                            {{ show(change.value) }}
                          }
                        </dd>
                      } @empty {
                        <dt>Details</dt><dd>No field changes recorded.</dd>
                      }
                    </dl>
                  </td>
                </tr>
              }
            } @empty {
              <tr><td colspan="5" class="no-data">{{ loading() ? 'Loading...' : 'Nothing in the log matches.' }}</td></tr>
            }
          </tbody>
        </table>
      </div>
      <mat-paginator
        [length]="page().total"
        [pageIndex]="pageIndex"
        [pageSize]="pageSize"
        [pageSizeOptions]="[25, 50, 100, 200]"
        (page)="paged($event)"
        showFirstLastButtons
      />
    </section>
  `,
})
export class AuditLog implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);

  /** From the query string, e.g. /audit?entity_type=ticket&entity_id=12 */
  readonly entity_type = input<string>();
  readonly entity_id = input<string>();
  protected readonly entityType = signal<string | undefined>(undefined);
  protected readonly entityId = signal<string | undefined>(undefined);

  protected readonly actions = ACTIONS;
  protected readonly loading = signal(true);
  protected readonly page = signal<AuditPage>({ total: 0, items: [], actors: [] });
  protected readonly actors = signal<AuditPage['actors']>([]);
  protected readonly open = signal<number | null>(null);
  protected readonly typed = new Subject<string>();
  protected action = '';
  protected actor: number | '' = '';
  protected from = '';
  protected to = '';
  protected pageIndex = 0;
  protected pageSize = 50;
  private query = '';

  constructor() {
    this.typed.pipe(debounceTime(300)).subscribe((text) => {
      this.query = text.trim();
      this.reload();
    });
  }

  ngOnInit(): void {
    this.entityType.set(this.entity_type());
    this.entityId.set(this.entity_id());
    this.load();
  }

  private readonly statCards = viewChild(StatCards);

  reload(): void {
    this.statCards()?.reload();
    this.pageIndex = 0;
    this.load();
  }

  paged(event: PageEvent): void {
    this.pageIndex = event.pageIndex;
    this.pageSize = event.pageSize;
    this.load();
  }

  clearEntity(): void {
    this.entityType.set(undefined);
    this.entityId.set(undefined);
    this.router.navigate(['/audit']);
    this.reload();
  }

  toggle(id: number): void {
    this.open.update((current) => (current === id ? null : id));
  }

  link(row: AuditEntry): string[] | null {
    if (!row.entity_id) return null;
    if (row.entity_type === 'ticket') return ['/tickets', row.entity_id];
    if (row.entity_type === 'kb_entry' && row.action !== 'kb.entry_deleted') return ['/knowledge-base', row.entity_id];
    return null;
  }

  isDiff(value: unknown): value is { before: unknown; after: unknown } {
    return !!value && typeof value === 'object' && 'before' in value && 'after' in value;
  }

  show(value: unknown): string {
    if (value === null || value === undefined || value === '') return '(none)';
    if (Array.isArray(value)) return value.join(', ');
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  }

  private load(): void {
    this.loading.set(true);
    // Dates are whole days in local time; "to" includes that day.
    const toDay = this.to ? new Date(`${this.to}T00:00:00`) : null;
    if (toDay) toDay.setDate(toDay.getDate() + 1);
    this.api
      .audit({
        action: this.action,
        actor_id: this.actor,
        entity_type: this.entityType(),
        entity_id: this.entityId(),
        from: this.from ? new Date(`${this.from}T00:00:00`).toISOString() : null,
        to: toDay ? toDay.toISOString() : null,
        q: this.query,
        limit: this.pageSize,
        offset: this.pageIndex * this.pageSize,
      })
      .subscribe({
        next: (page) => {
          this.page.set(page);
          if (!this.actors().length || !this.actor) this.actors.set(page.actors);
          this.loading.set(false);
        },
        error: (error) => {
          this.notify.error(errorMessage(error, 'Could not load the audit log'));
          this.loading.set(false);
        },
      });
  }
}
