import { Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { ActivatedRouteSnapshot, NavigationEnd, NavigationStart, Router, RouterLink } from '@angular/router';
import { filter, map, startWith } from 'rxjs';
import { BreadcrumbService } from '../core/breadcrumb.service';

interface Crumb {
  label: string;
  link: string | null;
}

/** Dashboard / Section / Page, built from `data.breadcrumb` on the routes. */
@Component({
  selector: 'app-breadcrumbs',
  imports: [RouterLink, MatIconModule],
  template: `
    <nav class="breadcrumbs" aria-label="Breadcrumb">
      <ol>
        @for (crumb of crumbs(); track $index; let last = $last) {
          <li>
            @if (crumb.link && !last) {
              <a [routerLink]="crumb.link">
                @if ($first) {
                  <mat-icon aria-hidden="true">home</mat-icon>
                }
                {{ crumb.label }}
              </a>
            } @else {
              <span [attr.aria-current]="last ? 'page' : null">{{ crumb.label }}</span>
            }
            @if (!last) {
              <mat-icon class="crumb-sep" aria-hidden="true">chevron_right</mat-icon>
            }
          </li>
        }
      </ol>
    </nav>
  `,
})
export class Breadcrumbs {
  private readonly router = inject(Router);
  private readonly service = inject(BreadcrumbService);

  private readonly trail = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      startWith(null),
      map(() => this.build(this.router.routerState.snapshot.root)),
    ),
    { initialValue: [] as Crumb[] },
  );

  constructor() {
    // A page's own label belongs to that page only.
    this.router.events
      .pipe(filter((event) => event instanceof NavigationStart))
      .subscribe(() => this.service.set(null));
  }

  protected readonly crumbs = computed<Crumb[]>(() => {
    const trail = [...this.trail()];
    const current = this.service.current();
    if (current && trail.length) trail[trail.length - 1] = { ...trail[trail.length - 1], label: current };
    if (trail[0]?.label !== 'Dashboard') trail.unshift({ label: 'Dashboard', link: '/dashboard' });
    return trail;
  });

  private build(route: ActivatedRouteSnapshot): Crumb[] {
    const crumbs: Crumb[] = [];
    const segments: string[] = [];
    let node: ActivatedRouteSnapshot | null = route;
    while (node) {
      segments.push(...node.url.map((part) => part.path));
      const label = node.routeConfig?.data?.['breadcrumb'] as string | undefined;
      const parent = node.routeConfig?.data?.['parent'] as Crumb | undefined;
      if (parent && !crumbs.some((crumb) => crumb.link === parent.link)) crumbs.push(parent);
      if (label && node.url.length) crumbs.push({ label, link: '/' + segments.join('/') });
      node = node.firstChild;
    }
    return crumbs;
  }
}
