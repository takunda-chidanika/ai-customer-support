import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import {
  Analytics,
  Assignee,
  AuditPage,
  ChatTurn,
  Entry,
  Message,
  Notifications,
  SlaRules,
  StatCard,
  SupportEvent,
  Ticket,
  User,
  UserCreate,
  UserUpdate,
} from './models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  events() {
    return this.http.get<SupportEvent[]>('/api/events');
  }

  poll() {
    return this.http.post<{ messages: number }>('/api/poll', {});
  }

  tickets(kind: 'ticket' | 'enquiry' = 'ticket') {
    return this.http.get<Ticket[]>('/api/tickets', { params: { kind } });
  }

  ticket(ticketId: number) {
    return this.http.get<Ticket>(`/api/tickets/${ticketId}`);
  }

  replyToTicket(ticketId: number, body: string, close = true, files: File[] = []) {
    if (!files.length) {
      return this.http.post<Ticket>(`/api/tickets/${ticketId}/reply`, { body, close });
    }
    const form = new FormData();
    form.append('body', body);
    form.append('close', String(close));
    for (const file of files) form.append('files', file, file.name);
    return this.http.post<Ticket>(`/api/tickets/${ticketId}/reply-with-files`, form);
  }

  /** The file as a blob, fetched with the login token (never a token in a URL). */
  attachment(id: number) {
    return this.http.get(`/api/attachments/${id}`, { responseType: 'blob' });
  }

  closeTicket(ticketId: number) {
    return this.http.post<Ticket>(`/api/tickets/${ticketId}/close`, {});
  }

  reopenTicket(ticketId: number) {
    return this.http.post<Ticket>(`/api/tickets/${ticketId}/reopen`, {});
  }

  /** userId null unassigns. Agents may only pass their own id. */
  promoteTicket(id: number) {
    return this.http.post<Ticket>(`/api/tickets/${id}/promote`, {});
  }

  setAssignee(ticketId: number, userId: number | null) {
    return this.http.put<Ticket>(`/api/tickets/${ticketId}/assignee`, { user_id: userId });
  }

  assignees() {
    return this.http.get<Assignee[]>('/api/assignees');
  }

  syncTicket(ticketId: number) {
    return this.http.post<{ demo: boolean; customer: number; gmail: number }>(`/api/tickets/${ticketId}/sync`, {});
  }

  stats(page: string) {
    return this.http.get<StatCard[]>(`/api/stats/${page}`);
  }

  messages(ticketId: number) {
    return this.http.get<Message[]>(`/api/tickets/${ticketId}/messages`);
  }

  knowledgeBase() {
    return this.http.get<Entry[]>('/api/knowledge-base');
  }

  updateEntry(id: number, title: string, content: string) {
    return this.http.put<Entry>(`/api/knowledge-base/${id}`, { title, content });
  }

  createEntry(section: string, title: string, content: string) {
    return this.http.post<Entry>('/api/knowledge-base', { section, title, content });
  }

  deleteEntry(id: number) {
    return this.http.delete<void>(`/api/knowledge-base/${id}`);
  }

  analytics(days: number) {
    return this.http.get<Analytics>('/api/analytics', { params: { days } });
  }

  notifications() {
    return this.http.get<Notifications>('/api/notifications');
  }

  markNotificationsSeen() {
    return this.http.post<void>('/api/notifications/seen', {});
  }

  slaRules() {
    return this.http.get<SlaRules>('/api/sla');
  }

  saveSlaRules(rules: Pick<SlaRules, 'at_risk_percent' | 'auto_close_days' | 'auto_assign' | 'remind_after_minutes' | 'reassign_after_minutes' | 'business_hours' | 'targets'>) {
    return this.http.put<SlaRules>('/api/sla', rules);
  }

  addHoliday(day: string, name: string) {
    return this.http.post<{ day: string; name: string }>('/api/sla/holidays', { day, name });
  }

  deleteHoliday(day: string) {
    return this.http.delete<void>(`/api/sla/holidays/${day}`);
  }

  audit(filters: Record<string, string | number | null | undefined>) {
    const params: Record<string, string | number> = {};
    for (const [key, value] of Object.entries(filters)) if (value !== null && value !== undefined && value !== '') params[key] = value;
    return this.http.get<AuditPage>('/api/audit', { params });
  }

  chat(messages: ChatTurn[]) {
    return this.http.post<{ reply: string }>('/api/assistant/chat', { messages });
  }

  users() {
    return this.http.get<User[]>('/api/users');
  }

  createUser(user: UserCreate) {
    return this.http.post<User>('/api/users', user);
  }

  updateUser(id: number, user: UserUpdate) {
    return this.http.put<User>(`/api/users/${id}`, user);
  }

  deleteUser(id: number) {
    return this.http.delete<void>(`/api/users/${id}`);
  }
}
