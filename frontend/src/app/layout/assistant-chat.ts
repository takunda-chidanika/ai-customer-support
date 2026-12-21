import { Component, ElementRef, HostListener, inject, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { ApiService } from '../core/api.service';
import { errorMessage } from '../core/errors';
import { ChatTurn } from '../core/models';

const STORAGE_KEY = 'dashboard-assistant';
const MAX_TURNS = 20;
const SUGGESTIONS = [
  'How many tickets are escalated right now?',
  'What is the warranty on solar kit batteries?',
  'Draft a reply for the oldest escalated ticket',
];

/** Floating staff assistant. Read-only: it answers and drafts, it never sends anything. */
@Component({
  selector: 'app-assistant-chat',
  imports: [FormsModule, MatButtonModule, MatIconModule, MatTooltipModule],
  template: `
    @if (open()) {
      <section class="chat-panel" role="dialog" aria-label="Support assistant">
        <header class="chat-head">
          <div>
            <p class="chat-title"><span class="dot"></span>Assistant</p>
            <p class="chat-sub">Answers from the knowledge base and the support data. Never sends email.</p>
          </div>
          <button mat-icon-button (click)="clear()" matTooltip="New conversation" aria-label="New conversation">
            <mat-icon>restart_alt</mat-icon>
          </button>
          <button mat-icon-button (click)="open.set(false)" aria-label="Close the assistant">
            <mat-icon>close</mat-icon>
          </button>
        </header>

        <div class="chat-log" #log aria-live="polite">
          @for (turn of turns(); track $index) {
            <div class="chat-msg" [class.chat-mine]="turn.role === 'user'">{{ turn.content }}</div>
          } @empty {
            <p class="chat-hint">Ask about products, policies, tickets or numbers. For example:</p>
            @for (suggestion of suggestions; track suggestion) {
              <button type="button" class="chat-suggestion" (click)="send(suggestion)">{{ suggestion }}</button>
            }
          }
          @if (thinking()) {
            <div class="chat-msg chat-typing" aria-label="The assistant is typing"><span></span><span></span><span></span></div>
          }
          @if (error()) {
            <p class="form-error">{{ error() }}</p>
          }
        </div>

        <form class="chat-input" (ngSubmit)="send(draft)">
          <textarea
            name="draft"
            [(ngModel)]="draft"
            rows="2"
            maxlength="4000"
            placeholder="Ask a question..."
            aria-label="Your question"
            (keydown.enter)="onEnter($event)"
          ></textarea>
          <button mat-flat-button type="submit" [disabled]="!draft.trim() || thinking()" aria-label="Send">
            <mat-icon>send</mat-icon>
          </button>
        </form>
      </section>
    }

    <button
      type="button"
      class="chat-fab"
      [class.chat-fab-open]="open()"
      (click)="toggle()"
      [attr.aria-label]="open() ? 'Close the assistant' : 'Open the assistant'"
      [attr.aria-expanded]="open()"
    >
      <mat-icon>{{ open() ? 'close' : 'chat' }}</mat-icon>
    </button>
  `,
})
export class AssistantChat {
  private readonly api = inject(ApiService);
  private readonly log = viewChild<ElementRef<HTMLElement>>('log');
  protected readonly suggestions = SUGGESTIONS;
  protected readonly open = signal(false);
  protected readonly thinking = signal(false);
  protected readonly error = signal('');
  protected readonly turns = signal<ChatTurn[]>(readTurns());
  protected draft = '';

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.open.set(false);
  }

  toggle(): void {
    this.open.update((open) => !open);
    this.scrollDown();
  }

  onEnter(event: Event): void {
    const keyboard = event as KeyboardEvent;
    if (keyboard.shiftKey) return;
    keyboard.preventDefault();
    this.send(this.draft);
  }

  send(text: string): void {
    const question = text.trim();
    if (!question || this.thinking()) return;
    this.draft = '';
    this.error.set('');
    this.save([...this.turns(), { role: 'user', content: question }]);
    this.thinking.set(true);
    this.scrollDown();
    this.api.chat(this.turns().slice(-MAX_TURNS)).subscribe({
      next: ({ reply }) => {
        this.save([...this.turns(), { role: 'assistant', content: reply }]);
        this.thinking.set(false);
        this.scrollDown();
      },
      error: (error) => {
        this.error.set(errorMessage(error, 'The assistant is not available right now'));
        this.thinking.set(false);
      },
    });
  }

  clear(): void {
    this.save([]);
    this.error.set('');
  }

  private save(turns: ChatTurn[]): void {
    this.turns.set(turns);
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(turns));
  }

  private scrollDown(): void {
    setTimeout(() => {
      const element = this.log()?.nativeElement;
      if (element) element.scrollTop = element.scrollHeight;
    });
  }
}

function readTurns(): ChatTurn[] {
  try {
    return JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '[]');
  } catch {
    return [];
  }
}
