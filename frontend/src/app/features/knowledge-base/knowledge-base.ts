import { DatePipe, SlicePipe } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { Component, effect, inject, OnInit, signal, viewChild } from '@angular/core';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { MatTableDataSource, MatTableModule } from '@angular/material/table';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { errorMessage } from '../../core/errors';
import { Entry } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { PageHeader } from '../../shared/page-header';
import { StatCards } from '../../shared/stat-cards';
import { TableSearch } from '../../shared/table-search';

@Component({
  selector: 'app-knowledge-base',
  imports: [
    DatePipe, SlicePipe, RouterLink, MatButtonModule, MatIconModule, MatTableModule, MatSortModule, MatPaginatorModule, MatProgressBarModule,
    PageHeader, StatCards, TableSearch,
  ],
  template: `
    <app-page-header
      kicker="Answers"
      title="Knowledge base"
      [subtitle]="auth.isAdmin() ? 'What the assistant answers from. Open an entry to edit or delete it; the next reply uses the new text.' : 'What the assistant answers from. Only admins can change entries.'"
    >
      @if (auth.isAdmin()) {
        <a mat-flat-button routerLink="/knowledge-base/new"><mat-icon>add</mat-icon>Add entry</a>
      }
    </app-page-header>
    <app-stat-cards page="knowledge-base" />

    <section class="card table-card">
      <div class="table-toolbar"><app-table-search placeholder="Search entries" (search)="filter($event)" /></div>
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      }
      <div class="table-scroll">
        <table mat-table [dataSource]="dataSource" matSort matSortActive="section" matSortDirection="asc">
          <ng-container matColumnDef="section">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Section</th>
            <td mat-cell *matCellDef="let e"><span class="badge badge-muted">{{ e.section }}</span></td>
          </ng-container>
          <ng-container matColumnDef="title">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Title</th>
            <td mat-cell *matCellDef="let e" class="strong">{{ e.title }}</td>
          </ng-container>
          <ng-container matColumnDef="content">
            <th mat-header-cell *matHeaderCellDef>Content</th>
            <td mat-cell *matCellDef="let e" class="cell-truncate muted">{{ e.content | slice: 0 : 120 }}</td>
          </ng-container>
          <ng-container matColumnDef="updated_at">
            <th mat-header-cell *matHeaderCellDef mat-sort-header>Updated</th>
            <td mat-cell *matCellDef="let e">{{ e.updated_at | date: 'medium' }}</td>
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
            <td class="no-data" [attr.colspan]="columns.length">{{ loading() ? 'Loading...' : 'No entries found.' }}</td>
          </tr>
        </table>
      </div>
      <mat-paginator [pageSizeOptions]="[10, 25, 50]" [pageSize]="10" showFirstLastButtons />
    </section>
  `,
})
export class KnowledgeBase implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);
  private readonly sort = viewChild(MatSort);
  private readonly paginator = viewChild(MatPaginator);

  protected readonly columns = ['section', 'title', 'content', 'updated_at'];
  protected readonly dataSource = new MatTableDataSource<Entry>([]);
  protected readonly loading = signal(true);

  constructor() {
    effect(() => {
      this.dataSource.sort = this.sort() ?? null;
      this.dataSource.paginator = this.paginator() ?? null;
    });
  }

  ngOnInit(): void {
    this.api.knowledgeBase().subscribe({
      next: (entries) => {
        this.dataSource.data = entries;
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load the knowledge base'));
        this.loading.set(false);
      },
    });
  }

  filter(value: string): void {
    this.dataSource.filter = value.trim().toLowerCase();
    this.dataSource.paginator?.firstPage();
  }

  open(entry: Entry): void {
    this.router.navigate(['/knowledge-base', entry.id]);
  }
}
