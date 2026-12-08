// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { expect, it } from 'vitest';
import {
  activeBinding, deploymentScope, deploymentStatus, deploymentSummary, deploymentsFor,
  registryDeployments, revisionDeployments, slotDisplay, snapshotFrom,
} from './ai-center-types';
import type { Deployment, Provider, Registry } from './ai-center-types';

const hosted: Provider = {
  id: 'p-hosted', name: 'OpenAI', endpoint: 'https://api.openai.com/v1',
  enabled: true, has_api_key: true, execution: 'HOSTED', protocol: 'openai',
};
const local: Provider = {
  id: 'p-local', name: 'Nội bộ', endpoint: 'http://model.local:8000/v1',
  enabled: true, has_api_key: false, execution: 'LOCAL', protocol: 'openai',
};
const disabled: Provider = { ...local, id: 'p-disabled', name: 'Nội bộ tắt', enabled: false };

function deployment(id: string, provider_id: string, overrides: Partial<Deployment> = {}): Deployment {
  return {
    id, revision: 'rev-1', provider_id, model_name: null, weight: 1, priority: 0,
    rpm: null, tpm: null, enabled: true, ...overrides,
  };
}

function registry(overrides: Partial<Registry> = {}): Registry {
  return {
    providers: [hosted, local],
    models: [{
      revision: 'rev-1', name: 'gpt-4o', provider_id: 'p-hosted', purpose: 'LLM',
      dimension: null, input_chars: 24000, output_tokens: 1024,
    }],
    slots: [{ purpose: 'LLM', revision: 'rev-1' }],
    deployments: [deployment('d-hosted', 'p-hosted')],
    processing_settings: { allow_hosted_personal: false, allow_hosted_application: false },
    assistant_settings: { working_context_limit: 16384 },
    operations: [],
    ...overrides,
  };
}

it('selects enabled deployments on enabled providers and sorts by priority then id', () => {
  const value = registry({
    providers: [hosted, local, disabled],
    deployments: [
      deployment('z', 'p-hosted', { priority: 2 }),
      deployment('b', 'p-local', { priority: 1 }),
      deployment('a', 'p-local', { priority: 1 }),
      deployment('off', 'p-hosted', { enabled: false }),
      deployment('provider-off', 'p-disabled'),
      deployment('missing', 'p-missing'),
      deployment('other', 'p-hosted', { revision: 'rev-other' }),
    ],
  });
  expect(deploymentsFor(value, 'rev-1').map(row => row.id)).toEqual(['a', 'b', 'z']);
  expect(revisionDeployments(value, 'rev-1').map(row => row.id))
    .toEqual(['missing', 'off', 'provider-off', 'a', 'b', 'z']);
});

it('activates a slot from a secondary deployment when the legacy provider is gone', () => {
  const model = registry().models[0];
  const value = registry({
    providers: [local],
    models: [{ ...model, provider_id: null }],
    deployments: [deployment('d-local', 'p-local')],
  });
  expect(slotDisplay(value, 'LLM')).toMatchObject({
    active: true, deployments: [{ id: 'd-local' }],
  });
  expect(activeBinding(value, 'LLM')?.deployments.map(row => row.id)).toEqual(['d-local']);
});

it('summarizes scope, provider names, and an unavailable slot', () => {
  const hostedRow = deploymentsFor(registry(), 'rev-1')[0];
  const localRow = deploymentsFor(registry({
    deployments: [deployment('d-local', 'p-local')],
  }), 'rev-1')[0];
  expect(deploymentScope([])).toBeNull();
  expect(deploymentSummary([])).toBe('Không có deployment đang bật');
  expect(deploymentSummary([hostedRow])).toBe('OpenAI · HOSTED');
  expect(deploymentScope([hostedRow, localRow])).toBe('LOCAL + HOSTED');
  expect(deploymentSummary([hostedRow, localRow])).toBe('2 đang bật · LOCAL + HOSTED');

  const off = registry({ deployments: [deployment('d-off', 'p-hosted', { enabled: false })] });
  expect(activeBinding(off, 'LLM')).toBeNull();
  expect(slotDisplay(off, 'LLM')).toMatchObject({ active: false, deployments: [] });
});

it('reports why a deployment cannot serve', () => {
  const value = registry({ providers: [hosted, local, disabled] });
  expect(deploymentStatus(value, deployment('d', 'p-hosted'))).toBe('ACTIVE');
  expect(deploymentStatus(value, deployment('d', 'p-hosted', { enabled: false }))).toBe('DISABLED');
  expect(deploymentStatus(value, deployment('d', 'p-disabled'))).toBe('PROVIDER_DISABLED');
  expect(deploymentStatus(value, deployment('d', 'p-disabled', { enabled: false })))
    .toBe('PROVIDER_DISABLED');
  expect(deploymentStatus(value, deployment('d', 'p-missing'))).toBe('PROVIDER_MISSING');
});

it('carries deployments into snapshots and treats a missing array as empty', () => {
  const value = registry();
  expect(snapshotFrom(value).deployments).toEqual(value.deployments);
  const older = { ...value, deployments: undefined } as unknown as Registry;
  expect(snapshotFrom(older).deployments).toEqual([]);
  expect(registryDeployments(older)).toEqual([]);
  expect(deploymentsFor(older, 'rev-1')).toEqual([]);
});
