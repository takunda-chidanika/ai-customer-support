import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { BreadcrumbService } from '../../core/breadcrumb.service';
import { errorMessage } from '../../core/errors';
import { Entry } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { ConfirmDialog } from '../../shared/confirm-dialog';

/** Centered form: add an entry (/knowledge-base/new, admins), or view / edit / delete one. */
@Component({
  selector: 'app-entry-form',
  imports: [
    ReactiveFormsModule, RouterLink, MatFormFieldModule, MatInputModule, MatSelectModule,
    MatButtonModule, MatIconModule, MatProgressBarModule,
  ],
  template: `
    <div class="form-page">
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      } @else if (isNew() || entry()) {
        <form class="card cut form-card" [formGroup]="form" (ngSubmit)="save()">
          <p class="label">{{ isNew() ? 'Knowledge base' : entry()?.section }}</p>
          <h1>{{ isNew() ? 'Add entry' : canEdit ? 'Edit entry' : 'Entry' }}</h1>
          @if (canEdit && entry(); as e) {
            <a class="history-link" [routerLink]="['/audit']" [queryParams]="{ entity_type: 'kb_entry', entity_id: e.id }">
              <mat-icon>history</mat-icon>History of this entry
            </a>
          }
          @if (!canEdit) {
            <p class="notice">Read only. Only admins can change the knowledge base.</p>
          }
          @if (isNew()) {
            <p class="notice">
              The assistant reads this on the next email. Write facts only, in plain sentences, the way
              you want customers to be told.
            </p>
            <mat-form-field appearance="outline">
              <mat-label>Section</mat-label>
              <mat-select formControlName="section">
                @for (section of sections(); track section) {
                  <mat-option [value]="section">{{ section }}</mat-option>
                }
              </mat-select>
              <mat-hint>Emails are sorted into these sections, so new entries join one of them.</mat-hint>
            </mat-form-field>
          }

          <mat-form-field appearance="outline">
            <mat-label>Title</mat-label>
            <input matInput formControlName="title" />
            @if (form.controls.title.hasError('required')) {
              <mat-error>A title is required</mat-error>
            }
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Content</mat-label>
            <textarea matInput formControlName="content" rows="14" class="mono"></textarea>
            <mat-hint>Plain text. The assistant reads this exactly as written.</mat-hint>
          </mat-form-field>

          @if (canEdit) {
            <div class="form-actions">
              @if (!isNew()) {
                <button mat-stroked-button type="button" class="btn-danger-outline push-left" (click)="remove()">
                  <mat-icon>delete</mat-icon>Delete
                </button>
              }
              <a mat-button routerLink="/knowledge-base">Cancel</a>
              <button mat-flat-button type="submit" [disabled]="form.invalid || form.pristine || saving()">
                <mat-icon>{{ isNew() ? 'add' : 'save' }}</mat-icon>{{ saving() ? 'Saving...' : isNew() ? 'Add entry' : 'Save' }}
              </button>
            </div>
          }
        </form>
      } @else {
        <p class="form-error">Entry not found.</p>
      }
    </div>
  `,
})
export class EntryForm implements OnInit {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  private readonly dialog = inject(MatDialog);
  private readonly breadcrumbs = inject(BreadcrumbService);
  readonly id = input<string>();

  protected readonly isNew = computed(() => !this.id());
  protected readonly canEdit = inject(AuthService).isAdmin();
  protected readonly entry = signal<Entry | undefined>(undefined);
  protected readonly sections = signal<string[]>([]);
  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly form = inject(FormBuilder).nonNullable.group({
    section: [''],
    title: ['', [Validators.required, Validators.maxLength(200)]],
    content: ['', Validators.required],
  });

  ngOnInit(): void {
    if (!this.canEdit) this.form.disable();
    if (this.isNew()) this.form.controls.section.addValidators(Validators.required);
    this.api.knowledgeBase().subscribe({
      next: (entries) => {
        this.sections.set([...new Set(entries.map((e) => e.section))].sort());
        if (!this.isNew()) {
          const entry = entries.find((e) => e.id === Number(this.id()));
          this.entry.set(entry);
          if (entry) {
            this.form.reset({ section: entry.section, title: entry.title, content: entry.content });
            this.breadcrumbs.set(entry.title);
          }
        }
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load the knowledge base'));
        this.loading.set(false);
      },
    });
  }

  save(): void {
    if (this.form.invalid) return;
    const { section, title, content } = this.form.getRawValue();
    const entry = this.entry();
    this.saving.set(true);
    const request = entry
      ? this.api.updateEntry(entry.id, title, content)
      : this.api.createEntry(section, title, content);
    request.subscribe({
      next: () => {
        this.notify.success(entry ? 'Entry saved' : 'Entry added');
        this.router.navigate(['/knowledge-base']);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not save the entry'));
        this.saving.set(false);
      },
    });
  }

  remove(): void {
    const entry = this.entry();
    if (!entry) return;
    this.dialog
      .open(ConfirmDialog, {
        width: '440px',
        data: {
          title: 'Delete this entry?',
          message: `"${entry.title}" is removed from ${entry.section}. The assistant stops using it on the next email. This can't be undone.`,
          confirm: 'Delete',
          danger: true,
        },
      })
      .afterClosed()
      .subscribe((yes) => {
        if (!yes) return;
        this.api.deleteEntry(entry.id).subscribe({
          next: () => {
            this.notify.success('Entry deleted');
            this.router.navigate(['/knowledge-base']);
          },
          error: (error) => this.notify.error(errorMessage(error, 'Could not delete the entry')),
        });
      });
  }
}
