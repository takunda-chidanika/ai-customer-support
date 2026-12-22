import { Component, computed, inject, input, OnDestroy, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { ApiService } from '../core/api.service';
import { Attachment } from '../core/models';

interface LightboxData {
  url: string;
  filename: string;
  note: string | null;
}

/** A larger view of a photo. */
@Component({
  selector: 'app-image-lightbox',
  imports: [MatDialogModule, MatButtonModule, MatIconModule],
  template: `
    <div class="lightbox">
      <img [src]="data.url" [alt]="data.filename" />
      <div class="lightbox-bar">
        <span class="cell-truncate">{{ data.filename }}</span>
        <a mat-stroked-button [href]="data.url" [attr.download]="data.filename"><mat-icon>download</mat-icon>Download</a>
        <button mat-flat-button mat-dialog-close><mat-icon>close</mat-icon>Close</button>
      </div>
      @if (data.note) {
        <p class="ai-note"><mat-icon aria-hidden="true">auto_awesome</mat-icon>AI note (staff only): {{ data.note }}</p>
      }
    </div>
  `,
})
export class ImageLightbox {
  protected readonly data = inject<LightboxData>(MAT_DIALOG_DATA);
}

/**
 * One attachment in a message: a photo thumbnail (opens larger), a video or voice-note player, or
 * a chip that downloads. The file is fetched with the login token and shown from a blob URL.
 */
@Component({
  selector: 'app-attachment-view',
  imports: [MatIconModule, MatButtonModule],
  template: `
    @let a = attachment();
    <figure class="attachment" [class.attachment-wide]="kind() !== 'file'">
      @if (failed()) {
        <span class="attachment-chip attachment-missing"><mat-icon>broken_image</mat-icon>{{ a.filename }} - could not load</span>
      } @else if (!url()) {
        <span class="attachment-chip"><mat-icon>hourglass_empty</mat-icon>Loading {{ a.filename }}...</span>
      } @else {
        @switch (kind()) {
          @case ('image') {
            <button type="button" class="attachment-thumb" (click)="enlarge()" [attr.aria-label]="'Open ' + a.filename">
              <img [src]="url()" [alt]="a.filename" loading="lazy" />
            </button>
          }
          @case ('video') {
            <video controls preload="metadata" [src]="url()"></video>
          }
          @case ('audio') {
            <audio controls preload="metadata" [src]="url()"></audio>
          }
          @default {
            <a class="attachment-chip" [href]="url()" [attr.download]="a.filename">
              <mat-icon>{{ a.content_type === 'application/pdf' ? 'picture_as_pdf' : 'attach_file' }}</mat-icon>
              {{ a.filename }} <span class="attachment-size">{{ size() }}</span>
            </a>
          }
        }
      }
      @if (kind() !== 'file' && url()) {
        <figcaption class="attachment-caption">
          <span class="cell-truncate">{{ a.filename }}</span>
          <span class="attachment-size">{{ size() }}</span>
          <a class="attachment-download" [href]="url()" [attr.download]="a.filename" aria-label="Download">
            <mat-icon>download</mat-icon>
          </a>
        </figcaption>
      }
      @if (a.ai_note) {
        <p class="ai-note"><mat-icon aria-hidden="true">auto_awesome</mat-icon>AI note (staff only): {{ a.ai_note }}</p>
      } @else if (a.ai_note_status === 'pending') {
        <p class="ai-note muted"><mat-icon aria-hidden="true">auto_awesome</mat-icon>AI note on its way...</p>
      }
    </figure>
  `,
})
export class AttachmentView implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly dialog = inject(MatDialog);
  readonly attachment = input.required<Attachment>();
  protected readonly url = signal<string | null>(null);
  protected readonly failed = signal(false);

  protected readonly kind = computed(() => {
    const type = this.attachment().content_type;
    // HEIC does not display in most browsers: offer it as a download.
    if (type.startsWith('image/') && type !== 'image/heic') return 'image';
    if (type.startsWith('video/')) return 'video';
    if (type.startsWith('audio/')) return 'audio';
    return 'file';
  });

  protected readonly size = computed(() => {
    const bytes = this.attachment().size_bytes;
    return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
  });

  ngOnInit(): void {
    this.api.attachment(this.attachment().id).subscribe({
      next: (blob) => this.url.set(URL.createObjectURL(blob)),
      error: () => this.failed.set(true),
    });
  }

  ngOnDestroy(): void {
    const url = this.url();
    if (url) URL.revokeObjectURL(url);
  }

  enlarge(): void {
    const a = this.attachment();
    this.dialog.open(ImageLightbox, {
      data: { url: this.url() ?? '', filename: a.filename, note: a.ai_note } satisfies LightboxData,
      maxWidth: '92vw',
      panelClass: 'lightbox-panel',
    });
  }
}
