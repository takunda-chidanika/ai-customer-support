import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { errorMessage } from '../../core/errors';
import { Role, User } from '../../core/models';
import { NotifyService } from '../../core/notify.service';
import { ConfirmData, ConfirmDialog } from '../../shared/confirm-dialog';

/** Centered form to add a user (no id) or edit one (/users/:id). */
@Component({
  selector: 'app-user-form',
  imports: [
    ReactiveFormsModule, RouterLink, MatFormFieldModule, MatInputModule, MatSelectModule,
    MatSlideToggleModule, MatButtonModule, MatIconModule, MatProgressBarModule,
  ],
  template: `
    <div class="form-page">
      <a mat-button routerLink="/users" class="back-link"><mat-icon>arrow_back</mat-icon>Users</a>
      @if (loading()) {
        <mat-progress-bar mode="indeterminate" />
      } @else if (isNew() || user()) {
        <form class="card cut form-card" [formGroup]="form" (ngSubmit)="save()">
          <p class="label">{{ isNew() ? 'New account' : 'Account' }}</p>
          <h1>{{ isNew() ? 'Add user' : user()?.full_name }}</h1>

          <mat-form-field appearance="outline">
            <mat-label>Email</mat-label>
            <input matInput type="email" formControlName="email" autocomplete="off" />
            @if (form.controls.email.hasError('email')) {
              <mat-error>Enter a valid email address</mat-error>
            }
            @if (!isNew()) {
              <mat-hint>The email can't be changed.</mat-hint>
            }
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Full name</mat-label>
            <input matInput formControlName="full_name" autocomplete="off" />
            @if (form.controls.full_name.hasError('required')) {
              <mat-error>A name is required</mat-error>
            }
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Role</mat-label>
            <mat-select formControlName="role">
              <mat-option value="agent">Agent - events, tickets, read the knowledge base</mat-option>
              <mat-option value="admin">Admin - everything, plus users and knowledge base edits</mat-option>
            </mat-select>
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>{{ isNew() ? 'Password' : 'New password' }}</mat-label>
            <input matInput type="password" formControlName="password" autocomplete="new-password" />
            <mat-hint>{{ isNew() ? 'At least 10 characters.' : 'Leave empty to keep the current password.' }}</mat-hint>
            @if (form.controls.password.hasError('minlength') || form.controls.password.hasError('required')) {
              <mat-error>At least 10 characters</mat-error>
            }
          </mat-form-field>

          @if (!isNew()) {
            <mat-slide-toggle formControlName="active" class="toggle">
              Active - can log in
            </mat-slide-toggle>
          }

          @if (isSelf()) {
            <p class="notice">This is your own account. You can't remove your own admin access or delete it.</p>
          }

          <div class="form-actions">
            @if (!isNew() && !isSelf()) {
              <button mat-stroked-button type="button" class="btn-danger-outline push-left" (click)="remove()">
                <mat-icon>delete</mat-icon>Delete
              </button>
            }
            <a mat-button routerLink="/users">Cancel</a>
            <button mat-flat-button type="submit" [disabled]="form.invalid || saving()">
              <mat-icon>save</mat-icon>{{ saving() ? 'Saving...' : isNew() ? 'Create user' : 'Save' }}
            </button>
          </div>
        </form>
      } @else {
        <p class="form-error">User not found.</p>
      }
    </div>
  `,
})
export class UserForm implements OnInit {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  private readonly dialog = inject(MatDialog);
  readonly id = input<string>();

  protected readonly isNew = computed(() => !this.id());
  protected readonly user = signal<User | undefined>(undefined);
  protected readonly isSelf = computed(() => this.user()?.id === this.auth.user()?.id);
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly form = inject(FormBuilder).nonNullable.group({
    email: ['', [Validators.required, Validators.email]],
    full_name: ['', [Validators.required, Validators.maxLength(120)]],
    role: ['agent' as Role, Validators.required],
    password: ['', [Validators.minLength(10), Validators.maxLength(200)]],
    active: [true],
  });

  ngOnInit(): void {
    if (this.isNew()) {
      this.form.controls.password.addValidators(Validators.required);
      return;
    }
    this.form.controls.email.disable();
    this.loading.set(true);
    this.api.users().subscribe({
      next: (users) => {
        const user = users.find((u) => u.id === Number(this.id()));
        this.user.set(user);
        if (user) {
          this.form.patchValue({ email: user.email, full_name: user.full_name, role: user.role, active: user.active });
          if (this.isSelf()) {
            this.form.controls.role.disable();
            this.form.controls.active.disable();
          }
        }
        this.loading.set(false);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not load the user'));
        this.loading.set(false);
      },
    });
  }

  save(): void {
    if (this.form.invalid) return;
    const value = this.form.getRawValue();
    this.saving.set(true);
    const user = this.user();
    const request = user
      ? this.api.updateUser(user.id, {
          full_name: value.full_name,
          role: value.role,
          active: value.active,
          ...(value.password ? { password: value.password } : {}),
        })
      : this.api.createUser({ email: value.email, full_name: value.full_name, role: value.role, password: value.password });
    request.subscribe({
      next: () => {
        this.notify.success(user ? 'User saved' : 'User created');
        if (user && this.isSelf()) this.auth.refresh();
        this.router.navigate(['/users']);
      },
      error: (error) => {
        this.notify.error(errorMessage(error, 'Could not save the user'));
        this.saving.set(false);
      },
    });
  }

  remove(): void {
    const user = this.user();
    if (!user) return;
    const data: ConfirmData = {
      title: 'Delete user?',
      message: `${user.full_name} (${user.email}) will no longer be able to log in. This can't be undone.`,
      confirm: 'Delete',
      danger: true,
    };
    this.dialog.open(ConfirmDialog, { data, width: '420px' }).afterClosed().subscribe((confirmed) => {
      if (!confirmed) return;
      this.api.deleteUser(user.id).subscribe({
        next: () => {
          this.notify.success('User deleted');
          this.router.navigate(['/users']);
        },
        error: (error) => this.notify.error(errorMessage(error, 'Could not delete the user')),
      });
    });
  }
}
