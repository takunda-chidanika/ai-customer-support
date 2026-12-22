import { DatePipe } from '@angular/common';
import { Component, effect, inject, OnInit, signal, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { MatTableDataSource, MatTableModule } from '@angular/material/table';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { errorMessage } from '../../core/errors';
import { User } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';
import { StatCards } from '../../shared/stat-cards';
import { StatusBadge } from '../../shared/status-badge';
import { TableSearch } from '../../shared/table-search';

@Component({
  selector: 'app-users',
  imports: [
    DatePipe, RouterLink, MatTableModule, MatSortModule, MatPaginatorModule, MatProgressBarModule,
    MatButtonModule, MatIconModule, PageHeader, StatCards, StatusBadge, TableSearch,
  ],
  template: `
    <app-page-header kicker="Admin" title="Users" subtitle="Who can log in to the dashboard, and what they can do.">
      <a mat-flat-button routerLink="/users/new"><mat-icon>person_add</mat-icon>Add user</a>
    </app-page-header>
    <app-stat-cards page="users" />

    <section class="card table-card">
      <div class="table-toolbar"><app-table-search placeholder="Search users" (search)="filter($event)" /></div>
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      }
      <div class="table-scroll">
        <table mat-table [dataSource]="dataSource" matSort matSortActive="full_name" matSortDirection="asc">
          <ng-container matColumnDef="full_name">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Name</th>
            <td mat-cell *matCellDef="let u" class="strong">{{ u.full_name }}</td>
          </ng-container>
          <ng-container matColumnDef="email">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Email</th>
            <td mat-cell *matCellDef="let u">{{ u.email }}</td>
          </ng-container>
          <ng-container matColumnDef="role">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Role</th>
            <td mat-cell *matCellDef="let u"><app-status-badge [status]="u.role" /></td>
          </ng-container>
          <ng-container matColumnDef="active">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Status</th>
            <td mat-cell *matCellDef="let u"><app-status-badge [status]="u.active ? 'active' : 'disabled'" /></td>
          </ng-container>
          <ng-container matColumnDef="last_seen_at">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Last seen</th>
            <td mat-cell *matCellDef="let u">
              <span class="presence" [class.presence-online]="online(u)">
                <span class="presence-dot" aria-hidden="true"></span>{{ seen(u) }}
              </span>
            </td>
          </ng-container>
          <ng-container matColumnDef="created_at">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Created</th>
            <td mat-cell *matCellDef="let u">{{ u.created_at | date: 'mediumDate' }}</td>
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
            <td class="no-data" [attr.colspan]="columns.length">{{ loading() ? 'Loading...' : 'No users found.' }}</td>
          </tr>
        </table>
      </div>
      <mat-paginator [pageSizeOptions]="[10, 25, 50]" [pageSize]="10" showFirstLastButtons />
    </section>
  `,
})
export class Users implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  private readonly sort = viewChild(MatSort);
  private readonly paginator = viewChild(MatPaginator);

  protected readonly columns = ['full_name', 'email', 'role', 'active', 'last_seen_at', 'created_at'];

  /** On the dashboard in the last 15 minutes: what auto-assignment counts as online. */
  online(user: User): boolean {
    return !!user.last_seen_at && Date.now() - new Date(user.last_seen_at).getTime() < 15 * 60_000;
  }

  seen(user: User): string {
    if (!user.last_seen_at) return 'Never';
    if (this.online(user)) return 'Online';
    const minutes = Math.round((Date.now() - new Date(user.last_seen_at).getTime()) / 60_000);
    if (minutes < 60) return `${minutes} min ago`;
    const hours = Math.round(minutes / 60);
    return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
  }
  protected readonly dataSource = new MatTableDataSource<User>([]);
  protected readonly loading = signal(true);

  constructor() {
    effect(() => {
      this.dataSource.sort = this.sort() ?? null;
      this.dataSource.paginator = this.paginator() ?? null;
    });
  }

  ngOnInit(): void {
    this.api.users().subscribe({
      next: (users) => {
        this.dataSource.data = users;
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load users'));
        this.loading.set(false);
      },
    });
  }

  filter(value: string): void {
    this.dataSource.filter = value.trim().toLowerCase();
    this.dataSource.paginator?.firstPage();
  }

  open(user: User): void {
    this.router.navigate(['/users', user.id]);
  }
}
