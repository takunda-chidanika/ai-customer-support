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
import { MatSelectModule } from '@angular/material/select';
import { RouterLink } from '@angular/router';
import { forkJoin, Observable } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { BreadcrumbService } from '../../core/breadcrumb.service';
import { errorMessage } from '../../core/errors';
import { ACCEPTED_FILES, Assignee, customerOf, isDemo, MAX_FILE_MB, MAX_REPLY_FILES, Message, Ticket } from '../../core/models';
import { AttachmentView } from '../../shared/attachment-view';
import { NotifyService } from '../../core/notify.service';
import { ConfirmData, ConfirmDialog } from '../../shared/confirm-dialog';
import { SlaBadge, duration } from '../../shared/sla-badge';
import { StatusBadge } from '../../shared/status-badge';

@Component({
  selector: 'app-ticket-detail',
  imports: [
    DatePipe, FormsModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatTooltipModule,
    MatInputModule, MatProgressBarModule, MatSelectModule, RouterLink, SlaBadge, StatusBadge, AttachmentView,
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
            <p class="label">{{ t.kind === 'enquiry' ? 'Enquiry' : 'Ticket' }} #{{ t.id }}</p>
            <h1>{{ t.subject || '(no subject)' }}</h1>
            <p class="subtitle">{{ customer(t) }}</p>
          </div>
        </div>
        <div class="meta-row">
          <app-status-badge [status]="t.status" />
          @if (t.kind === 'enquiry') {
            <span class="badge badge-muted" matTooltip="Information only: answered by the assistant, no colleague needed yet">Enquiry</span>
          }
          <span class="channel" [class.channel-whatsapp]="t.channel === 'whatsapp'">
            <mat-icon aria-hidden="true">{{ t.channel === 'whatsapp' ? 'chat' : 'mail' }}</mat-icon>
            {{ t.channel === 'whatsapp' ? 'WhatsApp' : 'Email' }}
          </span>
          @if (t.category) {
            <span class="badge badge-muted">{{ t.category }}</span>
          }
          @if (t.proposed_action) {
            <span class="badge badge-attention">Proposed action: {{ t.proposed_action }}</span>
          }
          @if (t.channel === 'whatsapp') {
            <!-- WhatsApp messages arrive by webhook: nothing to sync. -->
          } @else if (demo(t)) {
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
          @if (t.kind === 'enquiry') {
            <button mat-stroked-button class="promote-btn" (click)="promote()" [disabled]="busy()">
              <mat-icon>confirmation_number</mat-icon>Make it a ticket
            </button>
          }
          @if (auth.isAdmin()) {
            <a class="history-link" [routerLink]="['/audit']" [queryParams]="{ entity_type: 'ticket', entity_id: t.id }">
              <mat-icon>history</mat-icon>History
            </a>
          }
        </div>

        <section class="assign-bar" aria-label="Assignment">
          <mat-icon aria-hidden="true">assignment_ind</mat-icon>
          <span class="assign-text">
            @if (t.assigned_to) {
              Assigned to <strong>{{ t.assigned_to === auth.user()?.id ? 'you' : (t.assigned_to_name || 'a colleague') }}</strong>
              @if (t.assigned_at) { <span class="muted">since {{ t.assigned_at | date: 'd MMM, HH:mm' }}</span> }
            } @else {
              Not assigned to anyone
            }
          </span>
          @if (auth.isAdmin()) {
            <mat-form-field class="assign-select" subscriptSizing="dynamic">
              <mat-label>Assign to</mat-label>
              <mat-select [value]="t.assigned_to ?? null" (selectionChange)="assign($event.value)" [disabled]="busy()">
                <mat-option [value]="null">Nobody</mat-option>
                @for (a of assignees(); track a.id) {
                  <mat-option [value]="a.id">
                    {{ a.full_name || a.email }} - {{ a.open_count }} open{{ a.online ? ', online' : '' }}
                  </mat-option>
                }
              </mat-select>
            </mat-form-field>
          } @else if (t.assigned_to !== auth.user()?.id && t.status !== 'closed') {
            <button mat-stroked-button type="button" (click)="assign(auth.user()?.id ?? null)" [disabled]="busy()">
              <mat-icon>pan_tool</mat-icon>Take it
            </button>
          }
        </section>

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
              @if (message.attachments?.length) {
                <div class="attachments">
                  @for (file of message.attachments; track file.id) {
                    <app-attachment-view [attachment]="file" />
                  }
                </div>
              }
              @if (message.channel === 'whatsapp' && message.direction === 'out' && message.delivery_status) {
                <p class="delivery" [class.delivery-failed]="failed(message.delivery_status)">
                  <mat-icon aria-hidden="true">{{ deliveryIcon(message.delivery_status) }}</mat-icon>
                  {{ deliveryLabel(message.delivery_status) }}
                </p>
              }
            </article>
          } @empty {
            <p class="subtitle">No messages saved for this ticket.</p>
          }
        </div>

        @if (t.sms?.length) {
          <section class="sms-log" aria-label="SMS notifications">
            <p class="label">SMS notifications</p>
            @for (sms of t.sms; track sms.id) {
              <div class="sms-row">
                <mat-icon aria-hidden="true">sms</mat-icon>
                <div>
                  <p class="strong">
                    {{ sms.kind === 'expired' ? 'Ticket expired' : 'Ticket closed' }} - to {{ sms.to_phone }}
                    <span class="badge" [class.badge-danger]="failed(sms.status)" [class.badge-muted]="!failed(sms.status)">{{ deliveryLabel(sms.status) }}</span>
                  </p>
                  <p class="subtitle">{{ sms.body }}</p>
                  @if (sms.error) {
                    <p class="form-error">{{ sms.error }}</p>
                  }
                  <p class="sla-note">{{ sms.created_at | date: 'medium' }} - one-way, replies are not read</p>
                </div>
              </div>
            }
          </section>
        }

        <section class="card cut action-card" aria-label="Handle this ticket">
          @if (t.status === 'closed') {
            <div class="closed-note">
              <mat-icon>task_alt</mat-icon>
              <div>
                <p class="strong">
                  @if (t.closed_reason === 'expired') {
                    Closed automatically - the customer didn't reply
                  } @else {
                    Closed{{ t.closed_by_name ? ' by ' + t.closed_by_name : '' }}
                  }
                </p>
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
            @if (t.channel === 'whatsapp' && t.reply_window_open === false) {
              <p class="window-warning" role="status">
                <mat-icon aria-hidden="true">schedule</mat-icon>
                WhatsApp only allows a reply within 24 hours of the customer's last message, and that time has
                passed. Ask them to message again, or contact them another way. You can still close the ticket.
              </p>
            }
            <mat-form-field appearance="outline" class="full">
              <mat-label>Your reply to {{ customer(t) }}{{ t.channel === 'whatsapp' ? ' on WhatsApp' : '' }}</mat-label>
              <textarea matInput rows="7" [(ngModel)]="draft" [maxlength]="t.channel === 'whatsapp' ? 4000 : 10000"
                        [disabled]="t.channel === 'whatsapp' && t.reply_window_open === false"></textarea>
              <mat-hint>
                {{ t.channel === 'whatsapp'
                  ? 'Sent on WhatsApp as written; long replies are split. Tip: the assistant can draft one.'
                  : 'Sent by email in the same thread, signed by you as written. Tip: the assistant can draft one.' }}
              </mat-hint>
            </mat-form-field>
            <div class="attach-row">
              <input #picker type="file" multiple hidden [accept]="accepted" (change)="pick(picker)" />
              <button mat-stroked-button type="button" (click)="picker.click()"
                      [disabled]="busy() || files().length >= maxFiles || (t.channel === 'whatsapp' && t.reply_window_open === false)">
                <mat-icon>attach_file</mat-icon>Attach
              </button>
              <span class="sla-note">Photos, videos, voice notes or PDFs - up to {{ maxFiles }} files, {{ maxMb }} MB each.</span>
              @for (file of files(); track $index) {
                <span class="attach-chip">
                  <mat-icon aria-hidden="true">{{ file.type.startsWith('image/') ? 'image' : file.type.startsWith('video/') ? 'movie' : file.type.startsWith('audio/') ? 'mic' : 'description' }}</mat-icon>
                  <span class="cell-truncate">{{ file.name }}</span>
                  <button type="button" class="attach-remove" (click)="unpick($index)" [attr.aria-label]="'Remove ' + file.name">
                    <mat-icon>close</mat-icon>
                  </button>
                </span>
              }
            </div>
            <div class="form-actions">
              <button mat-stroked-button class="push-left" (click)="closeOnly()" [disabled]="busy()">
                <mat-icon>done</mat-icon>Close without reply
              </button>
              <button mat-flat-button (click)="sendAndClose()"
                      [disabled]="(!draft.trim() && !files().length) || busy() || (t.channel === 'whatsapp' && t.reply_window_open === false)">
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
  protected readonly customer = customerOf;
  protected readonly demo = isDemo;

  private static readonly DELIVERY: Record<string, [string, string]> = {
    queued: ['schedule', 'Queued'], accepted: ['schedule', 'Queued'], sending: ['schedule', 'Sending'],
    sent: ['done', 'Sent'], delivered: ['done_all', 'Delivered'], read: ['visibility', 'Read'],
    failed: ['error', 'Not delivered'], undelivered: ['error', 'Not delivered'],
  };

  deliveryIcon(status: string): string {
    return TicketDetail.DELIVERY[status]?.[0] ?? 'schedule';
  }

  deliveryLabel(status: string): string {
    return TicketDetail.DELIVERY[status]?.[1] ?? status;
  }

  failed(status: string): boolean {
    return status === 'failed' || status === 'undelivered';
  }
  readonly id = input.required<string>();

  protected readonly ticket = signal<Ticket | null>(null);
  protected readonly assignees = signal<Assignee[]>([]);
  protected readonly messages = signal<Message[]>([]);
  protected readonly loading = signal(true);
  protected readonly syncState = signal<'idle' | 'syncing' | 'synced' | 'failed'>('idle');
  private syncedId = 0;
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected draft = '';
  protected readonly files = signal<File[]>([]);
  protected readonly accepted = ACCEPTED_FILES;
  protected readonly maxFiles = MAX_REPLY_FILES;
  protected readonly maxMb = MAX_FILE_MB;

  constructor() {
    // The bell can jump from one ticket to another on the same page: reload when the id changes.
    effect(() => {
      const id = Number(this.id());
      untracked(() => this.load(id));
    });
    if (this.auth.isAdmin()) {
      this.api.assignees().subscribe({ next: (list) => this.assignees.set(list), error: () => this.assignees.set([]) });
    }
  }

  assign(userId: number | null): void {
    const t = this.ticket();
    if (!t) return;
    this.busy.set(true);
    this.api.setAssignee(t.id, userId).subscribe({
      next: (ticket) => {
        this.ticket.set({ ...t, ...ticket });
        this.busy.set(false);
        this.notify.success(ticket.assigned_to ? `Assigned to ${ticket.assigned_to === this.auth.user()?.id ? 'you' : ticket.assigned_to_name}` : 'Unassigned');
      },
      error: (error) => {
        this.busy.set(false);
        this.notify.error(errorMessage(error, 'Could not change the assignment'));
      },
    });
  }

  /** Add picked files, checking type, size and count here too (the server checks again). */
  pick(picker: HTMLInputElement): void {
    const chosen = Array.from(picker.files ?? []);
    picker.value = '';
    const allowed = ACCEPTED_FILES.split(',');
    const next = [...this.files()];
    for (const file of chosen) {
      if (next.length >= MAX_REPLY_FILES) {
        this.notify.error(`Attach at most ${MAX_REPLY_FILES} files`);
        break;
      }
      if (!allowed.includes(file.type)) {
        this.notify.error(`${file.name}: only photos, videos, voice notes and PDFs can be sent`);
      } else if (file.size > MAX_FILE_MB * 1024 * 1024) {
        this.notify.error(`${file.name}: larger than ${MAX_FILE_MB} MB`);
      } else {
        next.push(file);
      }
    }
    this.files.set(next);
  }

  unpick(index: number): void {
    this.files.set(this.files().filter((_, i) => i !== index));
  }

  sendAndClose(): void {
    const t = this.ticket();
    const files = this.files();
    if (!t || (!this.draft.trim() && !files.length)) return;
    const withFiles = files.length ? ` with ${files.length} file${files.length > 1 ? 's' : ''}` : '';
    const demo = isDemo(t);
    const sms = t.customer_phone ? ' The customer also gets an SMS that the ticket is closed (if SMS is on).' : '';
    this.confirm({
      title: 'Send this reply?',
      message: demo
        ? 'This is a demo ticket, so no email is sent. The reply is saved and the ticket is closed.'
        : t.channel === 'whatsapp'
          ? `The reply${withFiles} is sent to ${t.customer_phone} on WhatsApp and the ticket is closed. It cannot be unsent.${sms}`
          : `The reply${withFiles} is emailed to ${t.customer_email} and the ticket is closed. An email cannot be unsent.${sms}`,
      confirm: 'Send and close',
    }, () => this.api.replyToTicket(t.id, this.draft.trim(), true, files), 'Reply sent, ticket closed');
  }

  closeOnly(): void {
    const t = this.ticket();
    if (!t) return;
    this.confirm({
      title: 'Close without replying?',
      message: (t.channel === 'whatsapp' ? 'The customer gets no WhatsApp reply.' : 'The customer gets no email.')
        + (t.customer_phone ? ' They get an SMS that the ticket is closed (if SMS is on).' : '')
        + ' If they write again, the assistant answers as usual.',
      confirm: 'Close ticket',
    }, () => this.api.closeTicket(t.id), 'Ticket closed');
  }

  promote(): void {
    const t = this.ticket();
    if (!t) return;
    this.run(this.api.promoteTicket(t.id), 'Now a ticket: it shows on the Tickets page');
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
        this.files.set([]);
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
    if (!t || t.channel === 'whatsapp' || isDemo(t) || this.syncedId === id) return;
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
