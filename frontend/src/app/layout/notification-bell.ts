import { DatePipe } from '@angular/common';
import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterLink } from '@angular/router';
import { switchMap, timer } from 'rxjs';
import { ApiService } from '../core/api.service';
import { AppNotification, Notifications } from '../core/models';

const ICONS: Record<AppNotification['kind'], string> = {
  escalation: 'priority_high',
  assigned: 'assignment_ind',
  'customer-reply': 'reply',
  failed: 'error',
  'sla-at-risk': 'schedule',
  'sla-breached': 'alarm',
};

/** Bell with an unread count; checks every 30 seconds while the user is logged in. */
@Component({
  selector: 'app-notification-bell',
  imports: [DatePipe, RouterLink, MatButtonModule, MatIconModule, MatMenuModule, MatTooltipModule],
  template: `
    <button
      mat-icon-button
      class="bell"
      [matMenuTriggerFor]="menu"
      (menuOpened)="refresh()"
      [attr.aria-label]="unread() ? unread() + ' unread notifications' : 'Notifications'"
      matTooltip="Notifications"
    >
      <mat-icon>notifications</mat-icon>
      @if (unread()) {
        <span class="bell-count" aria-hidden="true">{{ unread() > 9 ? '9+' : unread() }}</span>
      }
    </button>
    <mat-menu #menu="matMenu" xPosition="before" class="bell-menu">
      <div class="bell-head" (click)="$event.stopPropagation()" (keydown)="$event.stopPropagation()">
        <span class="label">Notifications</span>
        @if (unread()) {
          <button mat-button (click)="markSeen()">Mark all as read</button>
        }
      </div>
      @for (item of items(); track $index) {
        <a mat-menu-item class="bell-item" [class.unread]="item.unread" [routerLink]="item.link">
          <mat-icon [class]="'bell-icon bell-' + item.kind">{{ icons[item.kind] }}</mat-icon>
          <span class="bell-text">
            <span class="bell-title">{{ item.title }}</span>
            <span class="bell-detail">{{ item.detail }}</span>
            <span class="bell-time">{{ item.at | date: 'MMM d, HH:mm' }}</span>
          </span>
        </a>
      } @empty {
        <p class="bell-empty">Nothing new in the last 14 days.</p>
      }
    </mat-menu>
  `,
})
export class NotificationBell implements OnInit {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly icons = ICONS;
  protected readonly items = signal<AppNotification[]>([]);
  protected readonly unread = signal(0);

  ngOnInit(): void {
    timer(0, 30_000)
      .pipe(
        switchMap(() => this.api.notifications()),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({ next: (data) => this.show(data) });
  }

  refresh(): void {
    this.api.notifications().subscribe({ next: (data) => this.show(data) });
  }

  private show({ items, unread_count }: Notifications): void {
    this.items.set(items);
    this.unread.set(unread_count);
  }

  markSeen(): void {
    this.api.markNotificationsSeen().subscribe(() => {
      this.unread.set(0);
      this.items.update((items) => items.map((item) => ({ ...item, unread: false })));
    });
  }
}
