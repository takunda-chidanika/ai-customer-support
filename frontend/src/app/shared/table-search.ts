import { Component, input, output } from '@angular/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';

/** The search box above every data table. */
@Component({
  selector: 'app-table-search',
  imports: [MatFormFieldModule, MatInputModule, MatIconModule],
  template: `
    <mat-form-field appearance="outline" class="table-search" subscriptSizing="dynamic">
      <mat-icon matPrefix>search</mat-icon>
      <input
        matInput
        type="search"
        [placeholder]="placeholder()"
        [attr.aria-label]="placeholder()"
        (input)="search.emit($any($event.target).value)"
      />
    </mat-form-field>
  `,
})
export class TableSearch {
  readonly placeholder = input('Search');
  readonly search = output<string>();
}
