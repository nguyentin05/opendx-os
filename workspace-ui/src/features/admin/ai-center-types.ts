// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

export const purposes = ['LLM', 'EMBEDDING', 'VLM', 'RERANKER'] as const;
export type Purpose = typeof purposes[number];
export type Execution = 'HOSTED' | 'LOCAL';

export interface Provider {
  id: string;
  name: string;
  endpoint: string;
  enabled: boolean;
  has_api_key: boolean;
  execution: Execution;
  protocol: string;
}

export interface Model {
  revision: string;
  name: string;
  provider_id: string | null;
  purpose: Purpose;
  dimension: number | null;
  input_chars: number;
  output_tokens: number;
}

export interface Deployment {
  id: string;
  revision: string;
  provider_id: string;
  model_name?: string | null;
  weight: number;
  priority: number;
  rpm: number | null;
  tpm: number | null;
  enabled: boolean;
}

export interface ResolvedDeployment extends Deployment {
  provider: Provider;
}

export interface DeploymentDraft {
  provider_id: string;
  model_name?: string;
  weight: number;
  priority: number;
  rpm: number | null;
  tpm: number | null;
}

export interface DeploymentChanges {
  weight: number;
  priority: number;
  model_name?: string | null;
  rpm?: number;
  tpm?: number;
}

export interface ProbeTarget {
  revision: string;
  deploymentId?: string;
}

export type DeploymentStatus = 'ACTIVE' | 'DISABLED' | 'PROVIDER_DISABLED' | 'PROVIDER_MISSING';
export type DeploymentScope = 'LOCAL' | 'HOSTED' | 'LOCAL + HOSTED';

export interface Operation {
  revision: string;
  purpose: Purpose;
  state: string;
  input_tokens: number | null;
  output_tokens: number | null;
  created_at: string;
  finished_at: string | null;
}

export interface ProcessingSettings {
  allow_hosted_personal: boolean;
  allow_hosted_application: boolean;
}

export interface AssistantSettings {
  working_context_limit: number;
}

export interface Registry {
  providers: Provider[];
  models: Model[];
  slots: Array<{ purpose: Purpose; revision: string | null }>;
  deployments: Deployment[];
  processing_settings: ProcessingSettings;
  assistant_settings: AssistantSettings;
  operations: Operation[];
}

export interface MonitoringSnapshot {
  operations: Operation[];
  models: Model[];
  providers: Provider[];
  deployments: Deployment[];
  refreshedAt: number;
}

export interface KeyedOperation {
  key: string;
  operation: Operation;
}

export interface Binding {
  model: Model;
  deployments: ResolvedDeployment[];
}

export const minContextLimit = 4096;
export const maxContextLimit = 1048576;
export const maxInputChars = 4000000;
export const maxOutputTokens = 65536;

export const operationStates = [
  { value: 'MAY_HAVE_SENT', label: 'Đang chờ', tone: 'pending' },
  { value: 'SUCCEEDED', label: 'Thành công', tone: 'success' },
  { value: 'FAILED_UNSENT', label: 'Chưa gửi', tone: 'failed' },
  { value: 'UNCERTAIN', label: 'Không xác định', tone: 'warning' },
] as const;

export type OperationState = typeof operationStates[number]['value'];

export function purposeLabel(purpose: Purpose | string): string {
  return { LLM: 'LLM', EMBEDDING: 'Embedding', VLM: 'Vision', RERANKER: 'Reranker' }[purpose] ?? String(purpose);
}

export function statusFor(state: string) {
  return operationStates.find(row => row.value === state) ?? { value: state, label: state, tone: 'off' };
}

export function snapshotFrom(value: Registry): MonitoringSnapshot {
  return {
    operations: Array.isArray(value.operations) ? value.operations : [],
    models: Array.isArray(value.models) ? value.models : [],
    providers: Array.isArray(value.providers) ? value.providers : [],
    deployments: registryDeployments(value),
    refreshedAt: Date.now(),
  };
}

export function registryDeployments(
  registry: Pick<Registry, 'deployments'>,
): Deployment[] {
  return Array.isArray(registry.deployments) ? registry.deployments : [];
}

export function revisionDeployments(
  registry: Pick<Registry, 'deployments'>, revision: string,
): Deployment[] {
  return registryDeployments(registry)
    .filter(row => row.revision === revision)
    .sort((a, b) => a.priority - b.priority || a.id.localeCompare(b.id));
}

export function deploymentsFor(
  registry: Pick<Registry, 'providers' | 'deployments'>, revision: string,
): ResolvedDeployment[] {
  const providers = new Map(registry.providers.map(provider => [provider.id, provider]));
  return revisionDeployments(registry, revision).flatMap(deployment => {
    if (!deployment.enabled) return [];
    const provider = providers.get(deployment.provider_id);
    if (!provider?.enabled) return [];
    return [{ ...deployment, provider }];
  });
}

export function deploymentStatus(
  registry: Pick<Registry, 'providers'>, deployment: Deployment,
): DeploymentStatus {
  const provider = registry.providers.find(row => row.id === deployment.provider_id);
  if (!provider) return 'PROVIDER_MISSING';
  if (!provider.enabled) return 'PROVIDER_DISABLED';
  if (!deployment.enabled) return 'DISABLED';
  return 'ACTIVE';
}

export function deploymentScope(deployments: ResolvedDeployment[]): DeploymentScope | null {
  if (deployments.length === 0) return null;
  const classes = new Set(deployments.map(row => row.provider.execution));
  if (classes.size > 1) return 'LOCAL + HOSTED';
  return classes.has('HOSTED') ? 'HOSTED' : 'LOCAL';
}

export function deploymentSummary(deployments: ResolvedDeployment[]): string {
  if (deployments.length === 0) return 'Không có deployment đang bật';
  if (deployments.length === 1) {
    return `${deployments[0].provider.name} · ${deployments[0].provider.execution}`;
  }
  return `${deployments.length} đang bật · ${deploymentScope(deployments)}`;
}

export function activeBinding(
  registry: Pick<Registry, 'models' | 'providers' | 'slots' | 'deployments'>, purpose: Purpose,
): Binding | null {
  const revision = registry.slots.find(row => row.purpose === purpose)?.revision;
  if (!revision) return null;
  const model = registry.models.find(row => row.revision === revision && row.purpose === purpose);
  if (!model) return null;
  const deployments = deploymentsFor(registry, revision);
  if (deployments.length === 0) return null;
  return { model, deployments };
}

export function slotDisplay(
  registry: Pick<Registry, 'models' | 'providers' | 'slots' | 'deployments'>, purpose: Purpose,
) {
  const revision = registry.slots.find(row => row.purpose === purpose)?.revision ?? null;
  const model = revision ? registry.models.find(row => row.revision === revision && row.purpose === purpose) ?? null : null;
  const deployments = model ? deploymentsFor(registry, model.revision) : [];
  return {
    revision,
    model,
    deployments,
    active: deployments.length > 0,
  };
}

export function operationDuration(operation: Operation): number | null {
  const start = Date.parse(operation.created_at);
  const end = operation.finished_at ? Date.parse(operation.finished_at) : NaN;
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return null;
  return end - start;
}

export function formatDuration(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  if (value >= 1000) {
    return (value / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 2 }) + ' s';
  }
  return value.toLocaleString('vi-VN', { maximumFractionDigits: 0 }) + ' ms';
}

export function formatNumber(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return Number(value).toLocaleString('vi-VN');
}

export function formatPercent(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return (value * 100).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + '%';
}

export function formatTime(value: string | number | null | undefined): string {
  if (value == null || value === '') return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleTimeString('vi-VN', { hour12: false });
}

export function formatDateTime(value: string | number | null | undefined): string {
  if (value == null || value === '') return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('vi-VN');
}

export function countStates(operations: Operation[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const operation of operations) {
    counts[operation.state] = (counts[operation.state] ?? 0) + 1;
  }
  return counts;
}

export function successRate(operations: Operation[]): number | null {
  const counts = countStates(operations);
  const denominator = (counts.SUCCEEDED ?? 0) + (counts.FAILED_UNSENT ?? 0) + (counts.UNCERTAIN ?? 0);
  if (denominator === 0) return null;
  return (counts.SUCCEEDED ?? 0) / denominator;
}

export function averageSuccessDuration(operations: Operation[]): number | null {
  const durations = operations
    .filter(operation => operation.state === 'SUCCEEDED')
    .map(operationDuration)
    .filter((value): value is number => value !== null);
  if (durations.length === 0) return null;
  return durations.reduce((sum, value) => sum + value, 0) / durations.length;
}

export function keyedOperations(operations: Operation[]): KeyedOperation[] {
  const seen = new Map<string, number>();
  return operations.map(operation => {
    const tuple = [
      operation.created_at, operation.revision, operation.purpose, operation.state,
      operation.input_tokens, operation.output_tokens, operation.finished_at,
    ].join('|');
    const occurrence = seen.get(tuple) ?? 0;
    seen.set(tuple, occurrence + 1);
    return { key: tuple + '#' + occurrence, operation };
  });
}
