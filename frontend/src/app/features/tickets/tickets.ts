import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, OnInit, signal, viewChild } from '@angular/core';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { MatTableDataSource, MatTableModule } from '@angular/material/table';
import { ActivatedRoute, Router } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { errorMessage } from '../../core/errors';
import { customerOf, Ticket } from '../../core/models';
import { MatIconModule } from '@angular/material/icon';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';
import { StatCards } from '../../shared/stat-cards';
import { SlaBadge } from '../../shared/sla-badge';
import { StatusBadge } from '../../shared/status-badge';
import { TableSearch } from '../../shared/table-search';

@Component({
  selector: 'app-tickets',
  imports: [
    DatePipe, MatTableModule, MatSortModule, MatPaginatorModule, MatProgressBarModule,
    MatButtonToggleModule, MatIconModule, PageHeader, StatCards, SlaBadge, StatusBadge, TableSearch,
  ],
  template: `
    @if (enquiries) {
      <app-page-header kicker="Conversations" title="Enquiries"
        subtitle="Customers asking for information, answered by the assistant. One becomes a ticket as soon as it needs a colleague." />
      <app-stat-cards page="enquiries" />
    } @else {
      <app-page-header kicker="Conversations" title="Tickets"
        subtitle="Conversations that need a colleague: escalated, or answered by staff. Open one to read it." />
      <app-stat-cards page="tickets" />
    }

    <section class="card table-card">
      <div class="table-toolbar">
        @if (!enquiries) {
        <mat-button-toggle-group
          class="period"
          [value]="slaFilter()"
          (change)="setSla($event.value)"
          aria-label="Filter by SLA"
          hideSingleSelectionIndicator
        >
          <mat-button-toggle value="all">All</mat-button-toggle>
          <mat-button-toggle value="at_risk">At risk ({{ count('at_risk') }})</mat-button-toggle>
          <mat-button-toggle value="overdue">Overdue ({{ count('overdue') }})</mat-button-toggle>
        </mat-button-toggle-group>
        }
        <mat-button-toggle-group
          class="period"
          [value]="channelFilter()"
          (change)="setChannel($event.value)"
          aria-label="Filter by channel"
          hideSingleSelectionIndicator
        >
          <mat-button-toggle value="all">All channels</mat-button-toggle>
          <mat-button-toggle value="email"><mat-icon class="toggle-icon">mail</mat-icon>Email</mat-button-toggle>
          <mat-button-toggle value="whatsapp"><mat-icon class="toggle-icon">chat</mat-icon>WhatsApp</mat-button-toggle>
        </mat-button-toggle-group>
        @if (!enquiries) {
        <mat-button-toggle-group
          class="period"
          [value]="mineOnly() ? 'mine' : 'everyone'"
          (change)="setMine($event.value === 'mine')"
          aria-label="Filter by assignee"
          hideSingleSelectionIndicator
        >
          <mat-button-toggle value="everyone">Everyone</mat-button-toggle>
          <mat-button-toggle value="mine"><mat-icon class="toggle-icon">assignment_ind</mat-icon>Assigned to me ({{ mineCount() }})</mat-button-toggle>
        </mat-button-toggle-group>
        }
        <app-table-search [placeholder]="enquiries ? 'Search enquiries' : 'Search tickets'" (search)="filter($event)" />
      </div>
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      }
      <div class="table-scroll">
        <table mat-table [dataSource]="dataSource" matSort matSortActive="updated_at" matSortDirection="desc">
          <ng-container matColumnDef="subject">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Subject</th>
            <td mat-cell *matCellDef="let t" class="cell-truncate strong">{{ t.subject || '(no subject)' }}</td>
          </ng-container>
          <ng-container matColumnDef="channel">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Channel</th>
            <td mat-cell *matCellDef="let t">
              <span class="channel" [class.channel-whatsapp]="t.channel === 'whatsapp'">
                <mat-icon aria-hidden="true">{{ t.channel === 'whatsapp' ? 'chat' : 'mail' }}</mat-icon>
                {{ t.channel === 'whatsapp' ? 'WhatsApp' : 'Email' }}
              </span>
            </td>
          </ng-container>
          <ng-container matColumnDef="customer_email">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Customer</th>
            <td mat-cell *matCellDef="let t">{{ customer(t) }}</td>
          </ng-container>
          <ng-container matColumnDef="category">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Category</th>
            <td mat-cell *matCellDef="let t">{{ t.category ?? '-' }}</td>
          </ng-container>
          <ng-container matColumnDef="status">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Status</th>
            <td mat-cell *matCellDef="let t"><app-status-badge [status]="t.status" /></td>
          </ng-container>
          <ng-container matColumnDef="sla">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>SLA</th>
            <td mat-cell *matCellDef="let t"><app-sla-badge [clock]="t.sla" /></td>
          </ng-container>
          <ng-container matColumnDef="assigned_to_name">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Assigned to</th>
            <td mat-cell *matCellDef="let t">{{ t.assigned_to === me() ? 'You' : (t.assigned_to_name ?? '-') }}</td>
          </ng-container>
          <ng-container matColumnDef="proposed_action">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Proposed action</th>
            <td mat-cell *matCellDef="let t" class="mono">{{ t.proposed_action ?? '-' }}</td>
          </ng-container>
          <ng-container matColumnDef="updated_at">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Updated</th>
            <td mat-cell *matCellDef="let t">{{ t.updated_at | date: 'medium' }}</td>
          </ng-container>
          <tr mat-header-row *matHeaderRowDef="columns"></tr>
          <tr
            mat-row
            *matRowDef="let row; columns: columns"
            class="row-link"
            tabindex="0"
            (click)="open(row)"
            (keydown.enter)="open(row)"
          ></tr>
          <tr class="mat-mdc-row" *matNoDataRow>
            <td class="no-data" [attr.colspan]="columns.length">{{ loading() ? 'Loading...' : (enquiries ? 'No enquiries found.' : 'No tickets found.') }}</td>
          </tr>
        </table>
      </div>
      <mat-paginator [pageSizeOptions]="[10, 25, 50, 100]" [pageSize]="10" showFirstLastButtons />
    </section>
  `,
})
export class Tickets implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  private readonly sort = viewChild(MatSort);
  private readonly paginator = viewChild(MatPaginator);

  /** Enquiries page: same table, information-only conversations (route data kind 'enquiry'). */
  protected readonly enquiries = inject(ActivatedRoute).snapshot.data['kind'] === 'enquiry';
  protected readonly columns = this.enquiries
    ? ['subject', 'channel', 'customer_email', 'category', 'status', 'updated_at']
    : ['subject', 'channel', 'customer_email', 'category', 'status', 'sla', 'assigned_to_name', 'proposed_action', 'updated_at'];
  private readonly auth = inject(AuthService);
  protected readonly me = computed(() => this.auth.user()?.id ?? null);
  protected readonly mineOnly = signal(false);
  protected readonly slaFilter = signal<'all' | 'at_risk' | 'overdue'>('all');
  protected readonly channelFilter = signal<'all' | 'email' | 'whatsapp'>('all');
  protected readonly customer = customerOf;
  private readonly all = signal<Ticket[]>([]);
  private text = '';
  protected readonly dataSource = new MatTableDataSource<Ticket>([]);
  protected readonly loading = signal(true);

  constructor() {
    // Search text and the SLA toggle filter together.
    this.dataSource.filterPredicate = (ticket, raw) => {
      const { text, sla, channel, mine } = JSON.parse(raw) as { text: string; sla: string; channel: string; mine: number | null };
      if (mine !== null && ticket.assigned_to !== mine) return false;
      if (sla !== 'all' && ticket.sla?.state !== sla) return false;
      if (channel !== 'all' && ticket.channel !== channel) return false;
      if (!text) return true;
      return [ticket.subject, ticket.customer_email, ticket.customer_phone, ticket.channel, ticket.category,
        ticket.status, ticket.proposed_action, ticket.assigned_to_name]
        .join(' ')
        .toLowerCase()
        .includes(text);
    };
    // Most urgent first when sorting by SLA: running clocks by time left, finished ones last.
    this.dataSource.sortingDataAccessor = (ticket, column) => {
      if (column === 'sla') {
        const sla = ticket.sla;
        if (!sla) return Number.MAX_SAFE_INTEGER;
        return sla.stopped_at ? 1e9 + sla.remaining_minutes : sla.remaining_minutes;
      }
      return (ticket as unknown as Record<string, string | number>)[column] ?? '';
    };
    effect(() => {
      this.dataSource.sort = this.sort() ?? null;
      this.dataSource.paginator = this.paginator() ?? null;
    });
  }

  ngOnInit(): void {
    this.api.tickets(this.enquiries ? 'enquiry' : 'ticket').subscribe({
      next: (tickets) => {
        this.dataSource.data = tickets;
        this.all.set(tickets);
        this.applyFilter();
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, this.enquiries ? 'Could not load enquiries' : 'Could not load tickets'));
        this.loading.set(false);
      },
    });
  }

  filter(value: string): void {
    this.text = value.trim().toLowerCase();
    this.applyFilter();
  }

  setSla(value: 'all' | 'at_risk' | 'overdue'): void {
    this.slaFilter.set(value);
    this.applyFilter();
  }

  setChannel(value: 'all' | 'email' | 'whatsapp'): void {
    this.channelFilter.set(value);
    this.applyFilter();
  }

  setMine(value: boolean): void {
    this.mineOnly.set(value);
    this.applyFilter();
  }

  mineCount(): number {
    return this.all().filter((t) => t.assigned_to === this.me() && t.status !== 'closed').length;
  }

  count(state: string): number {
    return this.all().filter((t) => t.sla?.state === state).length;
  }

  private applyFilter(): void {
    this.dataSource.filter = JSON.stringify({
      text: this.text, sla: this.slaFilter(), channel: this.channelFilter(), mine: this.mineOnly() ? this.me() : null,
    });
    this.dataSource.paginator?.firstPage();
  }

  open(ticket: Ticket): void {
    this.router.navigate([this.enquiries ? '/enquiries' : '/tickets', ticket.id]);
  }
}
