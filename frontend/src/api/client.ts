/* IncidentForce — Centralized API client */
/* Consumes existing FastAPI REST APIs only. No backend modifications. */

import type {
  Incident,
  IncidentCreate,
  IncidentUpdate,
  IncidentEvent,
  AgentSession,
  AgentSessionCreate,
  AgentSessionLog,
  AgentSessionReport,
  Website,
  WebsiteCreate,
  WebsiteCheck,
  CheckResult,
  AgentType,
  Capability,
  HealthStatus,
  ErrorResponse,
  IncidentListParams,
  SessionListParams,
  WebsiteListParams,
  PaginationParams,
  AIChatResponse,
  AIInvestigationResponse,
} from '@/types/index';

// Use the deployed origin by default. Local development can point Vite at a
// separate backend with VITE_API_BASE; production never silently calls localhost.
const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    let code = 'unknown';
    try {
      const body = (await response.json()) as ErrorResponse;
      if (typeof body.detail === 'string') detail = body.detail || detail;
      else if (body.detail && typeof body.detail.detail === 'string') detail = body.detail.detail;
      code = (body.code || (typeof body.detail === 'object' ? body.detail.code : undefined) || code);
    } catch {
      // ignore JSON parse errors
    }
    throw new ApiError(detail, code, response.status);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  const contentType = response.headers.get('content-type') || '';
  if (!contentType.includes('application/json') && !contentType.includes('+json')) {
    throw new ApiError(
      `Expected a JSON response but received ${contentType || 'an unknown content type'} from ${response.url}. Check the API base URL and development proxy.`,
      'unexpected_content_type',
      response.status,
    );
  }
  return response.json();
}

function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const url = `${API_BASE}/api/v1${path}`;
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string>),
  };
  const token = sessionStorage.getItem('incidentforce_access_token');
  const teamId = localStorage.getItem('incidentforce_team_id');
  if (token) headers.Authorization = `Bearer ${token}`;
  if (teamId) headers['X-IncidentForce-Team'] = teamId;

  return fetch(url, {
    ...options,
    headers,
  }).then((res) => handleResponse<T>(res));
}

export const api = {
  /* Health */
  health: () => fetch(`${API_BASE}/health`).then((response) => handleResponse<HealthStatus>(response)),
  login: (email: string, password: string) => request<{ access_token: string; team_id?: string }>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  register: (email: string, display_name: string, password: string) => request<{ access_token: string; team_id: string }>('/auth/register', { method: 'POST', body: JSON.stringify({ email, display_name, password }) }),
  currentUser: () => request<{ id: string; email: string; display_name: string; teams: Array<{ id: string; role: string }> }>('/auth/me'),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  listNotifications: (unreadOnly = false) => request<Array<{ id: string; title: string; body: string; is_read: boolean; created_at: string }>>(`/notifications?unread_only=${unreadOnly}`),
  markNotificationRead: (id: string) => request<void>(`/notifications/${id}/read`, { method: 'POST' }),
  listApprovals: (teamId: string, status = 'pending') => request<Array<Record<string, unknown>>>(`/teams/${teamId}/approvals?status=${status}`),
  createApproval: (teamId: string, payload: { action: string; resource_type: string; resource_id: string; reason: string }) => request<Record<string, unknown>>(`/teams/${teamId}/approvals`, { method: 'POST', body: JSON.stringify(payload) }),
  decideApproval: (teamId: string, id: string, decision: 'approved' | 'rejected', comments?: string) => request<Record<string, unknown>>(`/teams/${teamId}/approvals/${id}/decision`, { method: 'POST', body: JSON.stringify({ decision, comments }) }),
  operationsReport: (teamId: string) => request<Record<string, unknown>>(`/teams/${teamId}/reports/operations`),
  auditEvents: (teamId: string) => request<Array<Record<string, unknown>>>(`/teams/${teamId}/audit`),
  teamMembers: (teamId: string) => request<Array<{ user_id: string; email: string; display_name: string; role: string }>>(`/teams/${teamId}/members`),
  createTeam: (name: string) => request<{ id: string; name: string; role: string }>('/teams', { method: 'POST', body: JSON.stringify({ name }) }),
  inviteTeamMember: (teamId: string, email: string, role: string) => request<{ invitation_token: string; email: string; role: string; expires_at: string }>(`/teams/${teamId}/invitations`, { method: 'POST', body: JSON.stringify({ email, role }) }),
  addTeamMember: (teamId: string, email: string, role: string) => request<{ user_id: string; role: string }>(`/teams/${teamId}/members`, { method: 'POST', body: JSON.stringify({ email, role }) }),
  acceptInvitation: (token: string, display_name: string, password: string) => request<Record<string, unknown>>('/auth/accept-invitation', { method: 'POST', body: JSON.stringify({ token, display_name, password }) }),
  updateTeamMember: (teamId: string, userId: string, role: string) => request<Record<string, unknown>>(`/teams/${teamId}/members/${userId}`, { method: 'PATCH', body: JSON.stringify({ role }) }),
  removeTeamMember: (teamId: string, userId: string) => request<void>(`/teams/${teamId}/members/${userId}`, { method: 'DELETE' }),

  /* Incidents */
  listIncidents: (params?: IncidentListParams) => {
    const search = new URLSearchParams();
    if (params?.skip !== undefined) search.set('skip', String(params.skip));
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.status) search.set('status', params.status);
    if (params?.severity) search.set('severity', params.severity);
    if (params?.service_id) search.set('service_id', params.service_id);
    const query = search.toString() ? `?${search}` : '';
    return request<Incident[]>(`/incidents${query}`);
  },
  getIncident: (id: string) => request<Incident>(`/incidents/${id}`),
  getIncidentEvents: (id: string) => request<IncidentEvent[]>(`/incidents/${id}/events`),
  createIncident: (data: IncidentCreate) =>
    request<Incident>('/incidents', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updateIncidentStatus: (id: string, data: IncidentUpdate) =>
    request<Incident>(`/incidents/${id}/status`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  /* Agent Sessions */
  listSessions: (params?: SessionListParams) => {
    const search = new URLSearchParams();
    if (params?.skip !== undefined) search.set('skip', String(params.skip));
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.status) search.set('status', params.status);
    if (params?.agent_type) search.set('agent_type', params.agent_type);
    if (params?.incident_id) search.set('incident_id', params.incident_id);
    const query = search.toString() ? `?${search}` : '';
    return request<AgentSession[]>(`/sessions${query}`);
  },
  getSession: (id: string) => request<AgentSession>(`/sessions/${id}`),
  createSession: (data: AgentSessionCreate) =>
    request<AgentSession>('/sessions', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  startSession: (id: string) =>
    request<AgentSession>(`/sessions/${id}/start`, { method: 'POST' }),
  pauseSession: (id: string) =>
    request<AgentSession>(`/sessions/${id}/pause`, { method: 'POST' }),
  resumeSession: (id: string) =>
    request<AgentSession>(`/sessions/${id}/resume`, { method: 'POST' }),
  stopSession: (id: string) =>
    request<AgentSession>(`/sessions/${id}/stop`, { method: 'POST' }),
  completeSession: (id: string) =>
    request<AgentSession>(`/sessions/${id}/complete`, { method: 'POST' }),
  failSession: (id: string, errorMessage?: string) => {
    const search = new URLSearchParams();
    if (errorMessage) search.set('error_message', errorMessage);
    const query = search.toString() ? `?${search}` : '';
    return request<AgentSession>(`/sessions/${id}/fail${query ? `?${query}` : ''}`, {
      method: 'POST',
    });
  },
  getSessionLogs: (id: string, params?: PaginationParams) => {
    const search = new URLSearchParams();
    if (params?.skip !== undefined) search.set('skip', String(params.skip));
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    const query = search.toString() ? `?${search}` : '';
    return request<AgentSessionLog[]>(`/sessions/${id}/logs${query}`);
  },
  getSessionReport: (id: string) => request<AgentSessionReport>(`/sessions/${id}/report`),

  /* Websites */
  listWebsites: (params?: WebsiteListParams) => {
    const search = new URLSearchParams();
    if (params?.skip !== undefined) search.set('skip', String(params.skip));
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.enabled !== undefined) search.set('enabled', String(params.enabled));
    const query = search.toString() ? `?${search}` : '';
    return request<Website[]>(`/websites${query}`);
  },
  getWebsite: (id: string) => request<Website>(`/websites/${id}`),
  createWebsite: (data: WebsiteCreate) =>
    request<Website>('/websites', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updateWebsite: (id: string, data: Partial<WebsiteCreate>) =>
    request<Website>(`/websites/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),
  runWebsiteCheck: (id: string) => request<CheckResult>(`/websites/${id}/check`, { method: 'POST' }),
  getWebsiteChecks: (id: string, params?: PaginationParams) => {
    const search = new URLSearchParams();
    if (params?.skip !== undefined) search.set('skip', String(params.skip));
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    const query = search.toString() ? `?${search}` : '';
    return request<WebsiteCheck[]>(`/websites/${id}/checks${query}`);
  },

  /* Capabilities / Agent type discovery */
  listAgentTypes: () => request<AgentType[]>('/capabilities/agents'),
  listCapabilities: (agentType?: string, enabledOnly?: boolean) => {
    const search = new URLSearchParams();
    if (agentType) search.set('agent_type', agentType);
    if (enabledOnly) search.set('enabled_only', 'true');
    const query = search.toString() ? `?${search}` : '';
    return request<Capability[]>(`/capabilities${query}`);
  },

  /* Advisory AI assistant */
  aiChat: (data: { message: string; conversation_history?: { role: 'user' | 'assistant'; content: string }[]; incident_id?: string }) =>
    request<AIChatResponse>('/ai/chat', { method: 'POST', body: JSON.stringify(data) }),
  investigateIncident: (incidentId: string) =>
    request<AIInvestigationResponse>(`/ai/incidents/${encodeURIComponent(incidentId)}/investigate`, { method: 'POST' }),

};

export { ApiError };
