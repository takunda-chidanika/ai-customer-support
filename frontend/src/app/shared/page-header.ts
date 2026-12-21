import { Component, input } from '@angular/core';

/** Page title block: a small uppercase label, the title, and actions on the right. */
@Component({
  selector: 'app-page-header',
  template: `
    <div class="page-header">
      <div>
        @if (kicker()) {
          <p class="label">{{ kicker() }}</p>
        }
        <h1>{{ title() }}</h1>
        @if (subtitle()) {
          <p class="subtitle">{{ subtitle() }}</p>
        }
      </div>
      <div class="page-actions"><ng-content /></div>
    </div>
  `,
})
export class PageHeader {
  readonly kicker = input('');
  readonly title = input.required<string>();
  readonly subtitle = input('');
}
