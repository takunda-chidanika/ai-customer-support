import { Component, computed, input } from '@angular/core';

const ATTENTION = new Set(['escalated', 'failed']);
const DONE = new Set(['processed', 'answered', 'closed', 'admin', 'active']);

/** Yellow for what needs attention, cobalt outline for done, faint outline for the rest. */
@Component({
  selector: 'app-status-badge',
  template: `<span class="badge" [class]="'badge badge-' + tone()">{{ status() }}</span>`,
})
export class StatusBadge {
  readonly status = input.required<string>();
  protected readonly tone = computed(() => {
    const status = this.status().toLowerCase();
    if (ATTENTION.has(status)) return 'attention';
    if (DONE.has(status)) return 'done';
    return 'muted';
  });
}
