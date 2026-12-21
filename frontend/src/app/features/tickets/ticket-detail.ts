import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { forkJoin, Observable } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { BreadcrumbService } from '../../core/breadcrumb.service';
import { errorMessage } from '../../core/errors';
import { Message, Ticket } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { ConfirmData, ConfirmDialog } from '../../shared/confirm-dialog';
import { SlaBadge, duration } from '../../shared/sla-badge';
import { StatusBadge } from '../../shared/status-badge';

@Component({
  selector: 'app-ticket-detail',
  imports: [
    DatePipe, FormsModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatTooltipModule,
    MatInputModule, MatProgressBarModule, RouterLink, SlaBadge, StatusBadge,
  ],
  template: `
    <div class="narrow">
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      } @else if (error()) {
        <p class="form-error">{{ error() }}</p>
      } @else if (ticket(); as t) {
        <div class="page-header">
          <div>
            <p class="label">Ticket #{{ t.id }}</p>
            <h1>{{ t.subject || '(no subject)' }}</h1>
            <p class="subtitle">{{ t.customer_email }}</p>
          </div>
        </div>
        <div class="meta-row">
          <app-status-badge [status]="t.status" />
          @if (t.category) {
            <span class="badge badge-muted">{{ t.category }}</span>
          }
          @if (t.proposed_action) {
            <span class="badge badge-attention">Proposed action: {{ t.proposed_action }}</span>
          }
          @if (t.gmail_thread_id.startsWith('demo-')) {
            <span class="badge badge-muted" matTooltip="Made up for the demo: emails sent to the inbox never land here">
              Demo - not connected to Gmail
            </span>
          } @else {
            @if ((t.thread_count ?? 1) > 1) {
              <span class="badge badge-muted" matTooltip="The customer wrote in more than one Gmail thread; all of them are shown here">
                {{ t.thread_count }} email threads
              </span>
            }
            <span class="sync-state" role="status">
              @switch (syncState()) {
                @case ('syncing') { <mat-icon>sync</mat-icon>Checking Gmail... }
                @case ('synced') { <mat-icon>cloud_done</mat-icon>Up to date with Gmail }
                @case ('failed') { <mat-icon>cloud_off</mat-icon>Couldn't reach Gmail, showing what's saved }
              }
            </span>
          }
          @if (auth.isAdmin()) {
            <a class="history-link" [routerLink]="['/audit']" [queryParams]="{ entity_type: 'ticket', entity_id: t.id }">
              <mat-icon>history</mat-icon>History
            </a>
          }
        </div>

        @if (t.sla_clocks?.length) {
          <section class="sla-strip" aria-label="Service levels">
            @for (c of t.sla_clocks; track c.clock) {
              <div class="sla-clock">
                <p class="label">{{ c.label }}</p>
                <app-sla-badge [clock]="c" />
                <p class="sla-when">
                  @if (c.stopped_at) {
                    Took {{ time(c.used_minutes) }} of {{ time(c.target_minutes) }}
                  } @else {
                    Due {{ c.due_at | date: 'EEE d MMM, HH:mm' }} - target {{ time(c.target_minutes) }}
                  }
                </p>
              </div>
            }
            <p class="sla-note">Business hours only: nights, Sundays and public holidays don't count.</p>
          </section>
        }

        <div class="conversation">
          @for (message of messages(); track message.id) {
            <article
              class="bubble"
              [class.bubble-out]="message.direction === 'out'"
              [class.bubble-human]="message.source === 'dashboard' || message.source === 'gmail'"
            >
              <p class="bubble-meta">
                <span>
                  @if (message.direction === 'in') {
                    Customer - {{ message.from_address }}
                  } @else if (message.source === 'dashboard') {
                    Reply by {{ message.sent_by_name || 'a colleague' }}
                  } @else if (message.source === 'gmail') {
                    Reply sent from Gmail
                  } @else {
                    Assistant reply
                  }
                </span>
                <span>{{ message.created_at | date: 'medium' }}</span>
              </p>
              <p class="bubble-body">{{ message.body }}</p>
            </article>
          } @empty {
            <p class="subtitle">No messages saved for this ticket.</p>
          }
        </div>

        <section class="card cut action-card" aria-label="Handle this ticket">
          @if (t.status === 'closed') {
            <div class="closed-note">
              <mat-icon>task_alt</mat-icon>
              <div>
                <p class="strong">Closed{{ t.closed_by_name ? ' by ' + t.closed_by_name : '' }}</p>
                <p class="subtitle">
                  {{ t.closed_at | date: 'medium' }}. If the customer writes again, the assistant answers as usual.
                </p>
              </div>
              <button mat-stroked-button (click)="reopen()" [disabled]="busy()">
                <mat-icon>undo</mat-icon>Reopen
              </button>
            </div>
          } @else {
            <p class="label">Reply to customer</p>
            <mat-form-field appearance="outline" class="full">
              <mat-label>Your reply to {{ t.customer_email }}</mat-label>
              <textarea matInput rows="7" [(ngModel)]="draft" maxlength="10000"></textarea>
              <mat-hint>Sent by email in the same thread, signed by you as written. Tip: the assistant can draft one.</mat-hint>
            </mat-form-field>
            <div class="form-actions">
              <button mat-stroked-button class="push-left" (click)="closeOnly()" [disabled]="busy()">
                <mat-icon>done</mat-icon>Close without reply
              </button>
              <button mat-flat-button (click)="sendAndClose()" [disabled]="!draft.trim() || busy()">
                <mat-icon>send</mat-icon>{{ busy() ? 'Working...' : 'Send and close' }}
              </button>
            </div>
          }
        </section>
      }
    </div>
  `,
})
export class TicketDetail {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly dialog = inject(MatDialog);
  private readonly breadcrumbs = inject(BreadcrumbService);
  protected readonly auth = inject(AuthService);
  protected readonly time = duration;
  readonly id = input.required<string>();

  protected readonly ticket = signal<Ticket | null>(null);
  protected readonly messages = signal<Message[]>([]);
  protected readonly loading = signal(true);
  protected readonly syncState = signal<'idle' | 'syncing' | 'synced' | 'failed'>('idle');
  private syncedId = 0;
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected draft = '';

  constructor() {
    // The bell can jump from one ticket to another on the same page: reload when the id changes.
    effect(() => {
      const id = Number(this.id());
      untracked(() => this.load(id));
    });
  }

  sendAndClose(): void {
    const t = this.ticket();
    if (!t || !this.draft.trim()) return;
    const demo = t.gmail_thread_id.startsWith('demo-');
    this.confirm({
      title: 'Send this reply?',
      message: demo
        ? 'This is a demo ticket, so no email is sent. The reply is saved and the ticket is closed.'
        : `The reply is emailed to ${t.customer_email} and the ticket is closed. An email cannot be unsent.`,
      confirm: 'Send and close',
    }, () => this.api.replyToTicket(t.id, this.draft.trim()), 'Reply sent, ticket closed');
  }

  closeOnly(): void {
    const t = this.ticket();
    if (!t) return;
    this.confirm({
      title: 'Close without replying?',
      message: 'The customer gets no email. If they write again, the assistant answers as usual.',
      confirm: 'Close ticket',
    }, () => this.api.closeTicket(t.id), 'Ticket closed');
  }

  reopen(): void {
    const t = this.ticket();
    if (!t) return;
    this.run(this.api.reopenTicket(t.id), 'Ticket reopened, back with a colleague');
  }

  private confirm(data: ConfirmData, action: () => Observable<Ticket>, done: string): void {
    this.dialog.open(ConfirmDialog, { data, width: '440px' }).afterClosed().subscribe((yes) => {
      if (yes) this.run(action(), done);
    });
  }

  private run(request: Observable<Ticket>, done: string): void {
    this.busy.set(true);
    request.subscribe({
      next: () => {
        this.notify.success(done);
        this.draft = '';
        this.busy.set(false);
        this.load(Number(this.id()), false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'That did not work'));
        this.busy.set(false);
      },
    });
  }

  /** Pull in anything Gmail has that we don't (e.g. a reply typed in Gmail), then reload. */
  private sync(id: number): void {
    const t = this.ticket();
    if (!t || t.gmail_thread_id.startsWith('demo-') || this.syncedId === id) return;
    this.syncedId = id;
    this.syncState.set('syncing');
    this.api.syncTicket(id).subscribe({
      next: (added) => {
        this.syncState.set('synced');
        if (added.customer + added.gmail > 0) this.load(id, false);
      },
      error: () => this.syncState.set('failed'),
    });
  }

  private load(id: number, showSpinner = true): void {
    if (showSpinner) this.loading.set(true);
    this.error.set('');
    forkJoin([this.api.ticket(id), this.api.messages(id)]).subscribe({
      next: ([ticket, messages]) => {
        this.ticket.set(ticket);
        this.messages.set(messages);
        this.breadcrumbs.set(`#${ticket.id} ${ticket.subject || '(no subject)'}`);
        this.loading.set(false);
        this.sync(id);
      },
      error: (error) => {
        this.error.set(errorMessage(error, 'Could not load the ticket'));
        this.loading.set(false);
      },
    });
  }
}
