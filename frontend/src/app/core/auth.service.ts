import { HttpClient } from '@angular/common/http';
import { computed, inject, Injectable, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, tap } from 'rxjs';
import { TokenResponse, User } from './models';

const TOKEN_KEY = 'dashboard-token';
const USER_KEY = 'dashboard-user';

/** Login state. Kept in sessionStorage, so it is gone when the tab closes. */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);

  readonly token = signal<string | null>(sessionStorage.getItem(TOKEN_KEY));
  readonly user = signal<User | null>(readUser());
  readonly isLoggedIn = computed(() => this.token() !== null);
  readonly isAdmin = computed(() => this.user()?.role === 'admin');

  login(email: string, password: string): Observable<TokenResponse> {
    return this.http.post<TokenResponse>('/api/auth/login', { email, password }).pipe(
      tap(({ token, user }) => {
        sessionStorage.setItem(TOKEN_KEY, token);
        this.token.set(token);
        this.setUser(user);
      }),
    );
  }

  /** Re-read the user, so a role change shows without logging in again. */
  refresh(): void {
    this.http.get<User>('/api/auth/me').subscribe((user) => this.setUser(user));
  }

  /** The user chose to log out: record it in the audit log, then clear the session. */
  signOut(): void {
    this.http.post('/api/auth/logout', {}).subscribe({ complete: () => this.logout(), error: () => this.logout() });
  }

  logout(): void {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
    sessionStorage.removeItem('dashboard-assistant');
    this.token.set(null);
    this.user.set(null);
    this.router.navigate(['/login']);
  }

  private setUser(user: User): void {
    sessionStorage.setItem(USER_KEY, JSON.stringify(user));
    this.user.set(user);
  }
}

function readUser(): User | null {
  try {
    return JSON.parse(sessionStorage.getItem(USER_KEY) ?? 'null');
  } catch {
    return null;
  }
}
