import { Component, inject, input, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { StatCard } from '../core/models';

/** At most four dark stat cards above a table. Numbers come from /api/stats/{page}. */
@Component({
  selector: 'app-stat-cards',
  template: `
    @if (cards().length) {
      <section class="kpis kpis-row" aria-label="Key numbers">
        @for (c of cards(); track c.label) {
          <div class="kpi card cut" [class.kpi-alert-on]="c.tone === 'alert'" [class.kpi-danger-on]="c.tone === 'danger'">
            <p class="label">{{ c.label }}</p>
            <p class="kpi-value">{{ show(c) }}</p>
            @if (c.note) {
              <p class="kpi-note">{{ c.note }}</p>
            }
          </div>
        }
      </section>
    }
  `,
})
export class StatCards implements OnInit {
  private readonly api = inject(ApiService);
  readonly page = input.required<string>();
  readonly cards = signal<StatCard[]>([]);

  ngOnInit(): void {
    this.reload();
  }

  reload(): void {
    // The four-card limit lives here, so no page can show more.
    this.api.stats(this.page()).subscribe({ next: (cards) => this.cards.set(cards.slice(0, 4)), error: () => this.cards.set([]) });
  }

  show(card: StatCard): string {
    if (card.kind !== 'ago') return String(card.value ?? 0);
    if (!card.value) return '-';
    const minutes = Math.max(0, Math.round((Date.now() - new Date(String(card.value)).getTime()) / 60000));
    if (minutes < 1) return 'just now';
    if (minutes < 60) return `${minutes}m ago`;
    const hours = Math.round(minutes / 60);
    if (hours < 48) return `${hours}h ago`;
    return `${Math.round(hours / 24)}d ago`;
  }
}
