import { Routes } from '@angular/router';
import { adminGuard, authGuard, guestGuard } from './core/guards';
import { AuditLog } from './features/audit/audit-log';
import { Dashboard } from './features/dashboard/dashboard';
import { Events } from './features/events/events';
import { EntryForm } from './features/knowledge-base/entry-form';
import { KnowledgeBase } from './features/knowledge-base/knowledge-base';
import { Login } from './features/login/login';
import { TicketDetail } from './features/tickets/ticket-detail';
import { Tickets } from './features/tickets/tickets';
import { SlaSettings } from './features/sla/sla-settings';
import { UserForm } from './features/users/user-form';
import { Users } from './features/users/users';
import { Shell } from './layout/shell';

const TICKETS = { label: 'Tickets', link: '/tickets' };
const ENQUIRIES = { label: 'Enquiries', link: '/enquiries' };
const KNOWLEDGE = { label: 'Knowledge base', link: '/knowledge-base' };
const USERS = { label: 'Users', link: '/users' };

export const routes: Routes = [
  { path: 'login', component: Login, canActivate: [guestGuard], title: 'Log in' },
  {
    path: '',
    component: Shell,
    canActivate: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      { path: 'dashboard', component: Dashboard, title: 'Dashboard', data: { breadcrumb: 'Dashboard' } },
      { path: 'events', component: Events, title: 'Events', data: { breadcrumb: 'Events' } },
      { path: 'tickets', component: Tickets, title: 'Tickets', data: { breadcrumb: 'Tickets' } },
      { path: 'enquiries', component: Tickets, title: 'Enquiries', data: { breadcrumb: 'Enquiries', kind: 'enquiry' } },
      {
        path: 'enquiries/:id',
        component: TicketDetail,
        title: 'Enquiry',
        data: { breadcrumb: 'Enquiry', parent: ENQUIRIES },
      },
      {
        path: 'tickets/:id',
        component: TicketDetail,
        title: 'Ticket',
        data: { breadcrumb: 'Ticket', parent: TICKETS },
      },
      {
        path: 'knowledge-base',
        component: KnowledgeBase,
        title: 'Knowledge base',
        data: { breadcrumb: 'Knowledge base' },
      },
      {
        path: 'knowledge-base/new',
        component: EntryForm,
        canActivate: [adminGuard],
        title: 'New entry',
        data: { breadcrumb: 'New entry', parent: KNOWLEDGE },
      },
      {
        path: 'knowledge-base/:id',
        component: EntryForm,
        title: 'Knowledge base entry',
        data: { breadcrumb: 'Entry', parent: KNOWLEDGE },
      },
      { path: 'sla', component: SlaSettings, canActivate: [adminGuard], title: 'SLA rules', data: { breadcrumb: 'SLA rules' } },
      { path: 'audit', component: AuditLog, canActivate: [adminGuard], title: 'Audit log', data: { breadcrumb: 'Audit log' } },
      { path: 'users', component: Users, canActivate: [adminGuard], title: 'Users', data: { breadcrumb: 'Users' } },
      {
        path: 'users/new',
        component: UserForm,
        canActivate: [adminGuard],
        title: 'Add user',
        data: { breadcrumb: 'Add user', parent: USERS },
      },
      {
        path: 'users/:id',
        component: UserForm,
        canActivate: [adminGuard],
        title: 'User',
        data: { breadcrumb: 'Edit user', parent: USERS },
      },
    ],
  },
  { path: '**', redirectTo: 'dashboard' },
];
