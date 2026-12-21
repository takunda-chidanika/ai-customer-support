import { DatePipe } from '@angular/common';
import { Component, effect, inject, OnInit, signal, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { MatTableDataSource, MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { ApiService } from '../../core/api.service';
import { errorMessage } from '../../core/errors';
import { SupportEvent } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';
import { StatCards } from '../../shared/stat-cards';
import { StatusBadge } from '../../shared/status-badge';
import { TableSearch } from '../../shared/table-search';

@Component({
  selector: 'app-events',
  imports: [
    DatePipe, MatTableModule, MatSortModule, MatPaginatorModule, MatProgressBarModule,
    MatButtonModule, MatIconModule, MatTooltipModule, PageHeader, StatCards, StatusBadge, TableSearch,
  ],
  template: `
    <app-page-header kicker="Activity" title="Events" subtitle="Every email the assistant picked up, newest first.">
      <button mat-flat-button (click)="checkInbox()" [disabled]="checking()">
        <mat-icon>{{ checking() ? 'hourglass_top' : 'refresh' }}</mat-icon>
        {{ checking() ? 'Checking...' : 'Check inbox now' }}
      </button>
    </app-page-header>
    <app-stat-cards page="events" />

    <section class="card table-card">
      <div class="table-toolbar"><app-table-search placeholder="Search events" (search)="filter($event)" /></div>
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      }
      <div class="table-scroll">
        <table mat-table [dataSource]="dataSource" matSort matSortActive="id" matSortDirection="desc">
          <ng-container matColumnDef="id">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>ID</th>
            <td mat-cell *matCellDef="let e">{{ e.id }}</td>
          </ng-container>
          <ng-container matColumnDef="status">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Status</th>
            <td mat-cell *matCellDef="let e"><app-status-badge [status]="e.status" /></td>
          </ng-container>
          <ng-container matColumnDef="attempts">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Attempts</th>
            <td mat-cell *matCellDef="let e">{{ e.attempts }}</td>
          </ng-container>
          <ng-container matColumnDef="error">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Error</th>
            <td mat-cell *matCellDef="let e" class="cell-truncate" [matTooltip]="e.error ?? ''">{{ e.error ?? '-' }}</td>
          </ng-container>
          <ng-container matColumnDef="gmail_message_id">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Gmail message</th>
            <td mat-cell *matCellDef="let e" class="mono">{{ e.gmail_message_id }}</td>
          </ng-container>
          <ng-container matColumnDef="created_at">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Received</th>
            <td mat-cell *matCellDef="let e">{{ e.created_at | date: 'medium' }}</td>
          </ng-container>
          <tr mat-header-row *matHeaderRowDef="columns"></tr>
          <tr mat-row *matRowDef="let row; columns: columns"></tr>
          <tr class="mat-mdc-row" *matNoDataRow>
            <td class="no-data" [attr.colspan]="columns.length">{{ loading() ? 'Loading...' : 'No events found.' }}</td>
          </tr>
        </table>
      </div>
      <mat-paginator [pageSizeOptions]="[10, 25, 50, 100]" [pageSize]="10" showFirstLastButtons />
    </section>
  `,
})
export class Events implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly statCards = viewChild(StatCards);
  private readonly sort = viewChild(MatSort);
  private readonly paginator = viewChild(MatPaginator);

  protected readonly columns = ['id', 'status', 'attempts', 'error', 'gmail_message_id', 'created_at'];
  protected readonly dataSource = new MatTableDataSource<SupportEvent>([]);
  protected readonly loading = signal(true);
  protected readonly checking = signal(false);

  constructor() {
    effect(() => {
      this.dataSource.sort = this.sort() ?? null;
      this.dataSource.paginator = this.paginator() ?? null;
    });
  }

  ngOnInit(): void {
    this.load();
  }

  filter(value: string): void {
    this.dataSource.filter = value.trim().toLowerCase();
    this.dataSource.paginator?.firstPage();
  }

  checkInbox(): void {
    this.checking.set(true);
    this.api.poll().subscribe({
      next: ({ messages }) => {
        this.notify.success(messages ? `Found ${messages} new email${messages === 1 ? '' : 's'}` : 'No new emails');
        this.checking.set(false);
        this.load();
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'The inbox check failed'));
        this.checking.set(false);
      },
    });
  }

  private load(): void {
    this.statCards()?.reload();
    this.loading.set(true);
    this.api.events().subscribe({
      next: (events) => {
        this.dataSource.data = events;
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load events'));
        this.loading.set(false);
      },
    });
  }
}
