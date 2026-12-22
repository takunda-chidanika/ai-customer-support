export type Role = 'admin' | 'agent';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  active: boolean;
  created_at: string;
  updated_at: string;
  last_seen_at?: string | null;
}

/** A colleague a ticket can be given to. */
export interface Assignee {
  id: number;
  full_name: string;
  email: string;
  open_count: number;
  online: boolean;
}

export interface TokenResponse {
  token: string;
  user: User;
}

export interface SupportEvent {
  id: number;
  gmail_message_id: string;
  status: string;
  attempts: number;
  error: string | null;
  created_at: string;
  processed_at: string | null;
}

export interface Ticket {
  id: number;
  gmail_thread_id: string | null;
  channel: 'email' | 'whatsapp';
  kind: 'enquiry' | 'ticket';
  subject: string;
  customer_email: string;
  customer_phone?: string | null;
  closed_reason?: 'colleague' | 'expired' | null;
  reply_window_open?: boolean;
  sms?: SmsNotification[];
  category: string | null;
  status: string;
  proposed_action: string | null;
  created_at: string;
  updated_at: string;
  closed_at?: string | null;
  closed_by_name?: string | null;
  thread_count?: number;
  escalated_at?: string | null;
  sla?: SlaClock | null;
  sla_clocks?: SlaClock[];
  assigned_to?: number | null;
  assigned_to_name?: string | null;
  assigned_at?: string | null;
}

export type SlaClockName = 'first_response' | 'pickup' | 'close';
export type SlaState = 'met' | 'breached' | 'on_track' | 'at_risk' | 'overdue';

export interface SlaClock {
  clock: SlaClockName;
  label: string;
  state: SlaState;
  started_at: string;
  stopped_at: string | null;
  due_at: string | null;
  target_minutes: number;
  used_minutes: number;
  remaining_minutes: number;
}

export interface Message {
  id: number;
  ticket_id: number;
  direction: 'in' | 'out';
  from_address: string;
  body: string;
  created_at: string;
  sent_by_name?: string | null;
  source: 'customer' | 'assistant' | 'dashboard' | 'gmail';
  channel?: 'email' | 'whatsapp';
  delivery_status?: string | null;
  gmail_thread_id?: string | null;
  attachments?: Attachment[];
}

/** A file that came with a message or that a colleague sent. */
export interface Attachment {
  id: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  /** Staff-only description of a customer photo. Never sent to the customer. */
  ai_note: string | null;
  ai_note_status: 'pending' | 'done' | 'failed' | 'skipped' | null;
}

/** What the reply box accepts: the same list the server checks. */
export const ACCEPTED_FILES = 'image/jpeg,image/png,image/webp,image/heic,application/pdf,video/mp4,video/3gpp,audio/ogg';
export const MAX_FILE_MB = 16;
export const MAX_REPLY_FILES = 5;

export interface Entry {
  id: number;
  section: string;
  title: string;
  content: string;
  updated_at: string;
}

export interface UserCreate {
  email: string;
  full_name: string;
  role: Role;
  password: string;
}

export interface UserUpdate {
  full_name: string;
  role: Role;
  active: boolean;
  password?: string;
}

export interface NameValue {
  name: string;
  value: number;
}

export interface Analytics {
  days: number;
  kpis: {
    tickets: number;
    enquiries: number;
    real_tickets: number;
    emails_handled: number;
    answered_by_ai: number;
    needed_person: number;
    open_escalations: number;
    closed: number;
    failed_events: number;
    median_first_response_minutes: number | null;
    median_hours_to_close: number | null;
  };
  trend: { bucket: 'day' | 'week'; points: TrendPoint[] };
  sla: {
    met_percent: number | null;
    breached: number;
    overdue_now: number;
    at_risk_now: number;
    by_clock: Record<SlaClockName, { met: number; breached: number; percent: number | null }>;
    median_pickup_hours: number | null;
  };
  hourly: { hour: number; emails: number }[];
  by_category: NameValue[];
  by_status: NameValue[];
  by_channel: NameValue[];
  proposed_actions: NameValue[];
  events: NameValue[];
  top_customers: NameValue[];
  needs_attention: {
    id: number;
    subject: string;
    customer_email: string;
    category: string | null;
    proposed_action: string | null;
    escalated_at: string | null;
    sla: SlaClock | null;
  }[];
}

export interface TrendPoint {
  bucket: string;
  tickets: number;
  answered_by_ai: number;
  needed_person: number;
  ai_share: number | null;
  median_first_response_minutes: number | null;
  median_pickup_hours: number | null;
  median_close_hours: number | null;
  sla_first_response: number | null;
  sla_pickup: number | null;
  sla_close: number | null;
  sla_counts: Record<SlaClockName, { met: number; finished: number }>;
}

export interface BusinessHours {
  weekday: number;
  opens: string;
  closes: string;
}

export interface Holiday {
  day: string;
  name: string;
}

export interface SlaTarget {
  id?: number;
  clock: SlaClockName;
  section: string | null;
  minutes: number;
}

export interface SlaRules {
  at_risk_percent: number;
  auto_close_days: number;
  auto_assign: boolean;
  remind_after_minutes: number;
  reassign_after_minutes: number;
  updated_at: string;
  business_hours: BusinessHours[];
  holidays: Holiday[];
  targets: SlaTarget[];
  sections: string[];
}

export interface AuditEntry {
  id: number;
  at: string;
  actor_id: number | null;
  actor_label: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  summary: string;
  changes: Record<string, unknown> | null;
  ip: string | null;
}

export interface AuditPage {
  total: number;
  items: AuditEntry[];
  actors: { actor_id: number | null; actor_label: string }[];
}

export interface AppNotification {
  kind: 'escalation' | 'assigned' | 'customer-reply' | 'failed' | 'sla-at-risk' | 'sla-breached';
  title: string;
  detail: string;
  link: string;
  at: string;
  unread: boolean;
}

export interface Notifications {
  unread_count: number;
  items: AppNotification[];
}

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export interface StatCard {
  label: string;
  value: number | string | null;
  note: string;
  tone: 'default' | 'alert' | 'danger';
  kind: 'count' | 'ago';
}

export interface SmsNotification {
  id: number;
  kind: 'closed' | 'expired';
  to_phone: string;
  body: string;
  status: string;
  error: string | null;
  created_at: string;
}

/** Who the ticket is with: their email, or their phone for WhatsApp. */
export function customerOf(t: { customer_email: string; customer_phone?: string | null }): string {
  return t.customer_email || t.customer_phone || '-';
}

export function isDemo(t: { gmail_thread_id: string | null }): boolean {
  return (t.gmail_thread_id ?? '').startsWith('demo-');
}
