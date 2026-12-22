import { Component, inject, OnInit } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { BRAND } from '../core/brand';
import { Breadcrumbs } from '../shared/breadcrumbs';
import { AssistantChat } from './assistant-chat';
import { NotificationBell } from './notification-bell';

/** The logged-in frame: dark cobalt sidebar with navigation per role, then the page. */
@Component({
  selector: 'app-shell',
  imports: [
    RouterOutlet, RouterLink, RouterLinkActive, MatButtonModule, MatIconModule,
    Breadcrumbs, NotificationBell, AssistantChat,
  ],
  template: `
    <div class="layout">
      <aside class="sidebar">
        <a class="brand" routerLink="/dashboard"><span class="dot"></span>{{ brand }} support</a>

        <nav class="side-nav" aria-label="Main">
          <p class="side-label">Menu</p>
          <a routerLink="/dashboard" routerLinkActive="active"><mat-icon>insights</mat-icon>Dashboard</a>
          <a routerLink="/events" routerLinkActive="active"><mat-icon>bolt</mat-icon>Events</a>
          <a routerLink="/tickets" routerLinkActive="active"><mat-icon>forum</mat-icon>Tickets</a>
          <a routerLink="/enquiries" routerLinkActive="active"><mat-icon>chat_bubble_outline</mat-icon>Enquiries</a>
          <a routerLink="/knowledge-base" routerLinkActive="active">
            <mat-icon>menu_book</mat-icon>Knowledge base
          </a>
          @if (auth.isAdmin()) {
            <p class="side-label">Admin</p>
            <a routerLink="/users" routerLinkActive="active"><mat-icon>group</mat-icon>Users</a>
            <a routerLink="/sla" routerLinkActive="active"><mat-icon>timer</mat-icon>SLA rules</a>
            <a routerLink="/audit" routerLinkActive="active"><mat-icon>history</mat-icon>Audit log</a>
          }
        </nav>

        <div class="who">
          <div class="who-text">
            <span class="who-name">{{ auth.user()?.full_name }}</span>
            <span class="who-email">{{ auth.user()?.email }}</span>
          </div>
          <span class="role-chip">{{ auth.user()?.role }}</span>
          <button mat-stroked-button class="btn-on-dark who-logout" (click)="auth.signOut()">
            <mat-icon>logout</mat-icon>Log out
          </button>
        </div>
      </aside>

      <div class="main">
        <header class="pagebar">
          <app-breadcrumbs />
          <app-notification-bell />
        </header>
        <main class="page"><router-outlet /></main>
      </div>
    </div>
    <app-assistant-chat />
  `,
})
export class Shell implements OnInit {
  protected readonly auth = inject(AuthService);
  protected readonly brand = BRAND;

  ngOnInit(): void {
    this.auth.refresh();
  }
}
