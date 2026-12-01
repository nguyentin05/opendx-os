// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import type { InstalledApp } from '../../types/registry';

export function isKnowledgeOnlyApp(app: InstalledApp): boolean {
  return app.tables.length === 0 && Boolean(app.knowledge?.version === 1
    && (app.knowledge.application || app.knowledge.personalLibrary?.enabled));
}

export function hasAppKnowledge(app: InstalledApp, role: string): boolean {
  const policy = app.knowledge?.application;
  return Boolean(app.knowledge?.version === 1 && policy
    && (policy.allowedRoles.includes(role) || policy.manageRoles.includes(role)));
}

export function allowsPersonalLibrary(app: InstalledApp, role: string): boolean {
  const knowledge = app.knowledge;
  return Boolean(knowledge?.version === 1 && knowledge.personalLibrary?.enabled
    && knowledge.personalLibrary.allowedRoles.includes(role));
}

export function knowledgeOnlyView(app: InstalledApp, role: string): 'sources' | 'library' | undefined {
  if (app.tables.length) return;
  if (hasAppKnowledge(app, role)) return 'sources';
  if (allowsPersonalLibrary(app, role)) return 'library';
}
