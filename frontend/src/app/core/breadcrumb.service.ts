import { Injectable, signal } from '@angular/core';

/** Lets a page name its own last breadcrumb, e.g. the ticket subject instead of "Ticket". */
@Injectable({ providedIn: 'root' })
export class BreadcrumbService {
  readonly current = signal<string | null>(null);

  set(label: string | null): void {
    this.current.set(label);
  }
}
