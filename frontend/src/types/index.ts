/* IncidentForce — TypeScript types for M6 frontend */

/* Backend API response types (verified against backend/app/schemas.py) */

export interface Service {
  id: string;
  name: string;
  description: string | null;
  owner_team: string | null;
  criticality: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface Incident {
  id: string;
  fingerprint: string;
  title: string;
  description: string | null;
  source: string;
  service_id: string | null;
  severity: 'critical' | 'high' | 'medium' | 'low';
  priority: 'critical' | 'high' | 'medium' | 'low';
  status: 'detected' | 'acknowledged' | 'investigating' | 'identified' | 'awaiting_approval' | 'resolving' | 'resolved' | 'failed';
  detected_at: string;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface IncidentEvent {
  id: string;
  incident_id: string;
  event_type: string;
  actor: string;
  timestamp: string;
  payload: Record<string, any> | null;
}

export interface GraphSyncOutbox {
  id: string;
  incident_id: string;
  operation: string;
  target_table: string;
  target_id: string;
  payload: Record<string, any> | null;
  status: string;
  retry_count: number;
  last_error: string | null;
  created_at: string;
  updated_at: string;
  synced_at: string | null;
}

export interface ErrorResponse {
  detail: string | { detail?: string; code?: string };
  code: string;
}

/* Agent Session types (M3) */

export interface AgentSession {
  id: string;
  agent_type: string;
  name: string;
  description: string | null;
  incident_id: string | null;
  input_data: Record<string, any> | null;
  status: 'created' | 'running' | 'paused' | 'stopped' | 'completed' | 'failed';
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  paused_at: string | null;
  resumed_at: string | null;
  stopped_at: string | null;
  completed_at: string | null;
  failed_at: string | null;
  updated_at: string;
  result_data: Record<string, any> | null;
}

export interface AgentSessionLog {
  id: string;
  session_id: string;
  event_type: string;
  message: string;
  log_metadata: Record<string, any> | null;
  timestamp: string;
}

export interface AgentSessionReport {
  id: string;
  agent_type: string;
  name: string;
  description: string | null;
  status: string;
  incident_id: string | null;
  created_at: string;
  started_at: string | null;
  paused_at: string | null;
  resumed_at: string | null;
  stopped_at: string | null;
  completed_at: string | null;
  failed_at: string | null;
  updated_at: string;
  input_data: Record<string, any> | null;
  result_data: Record<string, any> | null;
  error_message: string | null;
  total_duration_seconds: number | null;
  log_count: number;
  event_history: AgentSessionLog[];
}

/* Website types (M5) */

export interface Website {
  id: string;
  name: string;
  url: string;
  description: string | null;
  enabled: boolean;
  interval_seconds: number;
  timeout_seconds: number;
  expected_status_codes: number[] | null;
  expected_content: string | null;
  status: string;
  last_check_at: string | null;
  last_success_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WebsiteCheck {
  id: string;
  website_id: string;
  checked_at: string;
  status_code: number | null;
  response_time_ms: number | null;
  available: boolean;
  error_category: string | null;
  error_message: string | null;
}

export interface CheckResult {
  available: boolean;
  status_code: number | null;
  response_time_ms: number | null;
  error_category: string | null;
  error_message: string | null;
}

/* Capability / Agent type discovery (M4) */

export interface AgentType {
  type: string;
  name: string;
  description: string;
  capabilities: string[];
  metadata: Record<string, any>;
}

export interface Capability {
  id: string;
  name: string;
  description: string;
  agent_type: string;
  version: string;
  input_schema: Record<string, any>;
  output_schema: Record<string, any>;
  required_permissions: string[];
  enabled: boolean;
  metadata: Record<string, any>;
}

/* Health */

export interface HealthStatus {
  status: string;
  version: string;
  relate_sync: string;
  database: string;
}

/* API request types */

export interface IncidentCreate {
  fingerprint?: string;
  title: string;
  description?: string;
  source: string;
  service_id?: string;
  severity?: 'critical' | 'high' | 'medium' | 'low';
  priority?: 'critical' | 'high' | 'medium' | 'low';
  idempotency_key?: string;
}

export interface IncidentUpdate {
  status: 'detected' | 'acknowledged' | 'investigating' | 'identified' | 'awaiting_approval' | 'resolving' | 'resolved' | 'failed';
}

export interface AgentSessionCreate {
  agent_type: string;
  name: string;
  description?: string;
  incident_id?: string;
  input_data?: Record<string, any>;
}

export interface WebsiteCreate {
  name: string;
  url: string;
  description?: string;
  enabled?: boolean;
  interval_seconds?: number;
  timeout_seconds?: number;
  expected_status_codes?: number[];
  expected_content?: string;
}

export type AIConversationRole = 'user' | 'assistant';

export interface AIConversationMessage {
  role: AIConversationRole;
  content: string;
}

export interface AIChatResponse {
  response: string;
  model: string;
  usage: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number } | null;
  context_summary: string;
}

export interface AIEvidenceFinding {
  fact: string;
  evidence_refs: string[];
}

export interface AIRootCauseHypothesis {
  hypothesis: string;
  rationale: string;
  evidence_refs: string[];
  confidence: number;
}

export interface AISupportingEvidence {
  reference_id: string;
  source: string;
  detail: string;
}

export interface AIRecommendation {
  recommendation: string;
  rationale: string;
  evidence_refs: string[];
}

export interface AIInvestigationResponse {
  incident_id: string;
  summary: string;
  confirmed_facts: AIEvidenceFinding[];
  root_cause_hypotheses: AIRootCauseHypothesis[];
  supporting_evidence: AISupportingEvidence[];
  recommended_investigation_steps: AIRecommendation[];
  recommended_recovery_actions: AIRecommendation[];
  confidence: number;
  limitations: string[];
}

/* UI-specific types (not from backend) */

export interface SeverityInfo {
  label: string;
  color: string;
  bgColor: string;
}

export interface StatusInfo {
  label: string;
  color: string;
  bgColor: string;
}

export interface NavItem {
  href: string;
  label: string;
  icon: string;
}

export interface PaginationParams {
  skip?: number;
  limit?: number;
}

export interface IncidentListParams extends PaginationParams {
  status?: string;
  severity?: string;
  service_id?: string;
}

export interface SessionListParams extends PaginationParams {
  status?: string;
  agent_type?: string;
  incident_id?: string;
}

export interface WebsiteListParams extends PaginationParams {
  enabled?: boolean;
}
