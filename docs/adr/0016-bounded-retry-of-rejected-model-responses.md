---
title: Bounded retry of rejected model responses
description: The gateway retries an explicit provider rejection, never an ambiguous send, so transient capacity errors do not fail a turn outright.
diataxis: explanation
status: active
last_reviewed: 2026-12-05
---

# ADR 0016: Bounded retry of rejected model responses

Accepted on 2026-12-05.

## Context

[ADR 0010](0010-model-operations-without-monetary-admission.md) forbids resending
an operation that may have been sent, because the gateway cannot know whether the
provider processed it. That rule is about an *ambiguous* outcome: a timeout or a
dropped connection leaves the call in doubt.

A provider rejection is not ambiguous. When the provider returns an HTTP status
such as 429, 503, or 500/502, it answered the request and did not process it. A
second send cannot duplicate a model result, so it is safe to retry that
rejection without weakening the promise that an uncertain operation is never
replayed.

## Decision

1. The gateway retries only a rejected response: 429 without
   `insufficient_quota`, 503, and 500/502. Retries are bounded at two, with a
   short exponential backoff plus jitter. No other error is retried: a timeout
   or connection failure keeps `MODEL_CALL_UNCERTAIN` and is never resent.
2. The retry stays inside one claimed operation key. The operation is claimed
   once and finished once; a retry adds a POST, not a ledger row, so the
   one-key-one-operation boundary of ADR 0010 is unchanged.
3. Every attempt repeats the binding and processing fence and the call's time
   limit, and never switches model. The Assistant supplies its turn-lease check,
   which runs before each attempt and before the backoff, so a retry cannot
   sleep or send past the turn deadline.
4. Permanent rejections fail at once with no retry. A context-window rejection
   maps to `MODEL_INPUT_TOO_LARGE`; authentication, permission, bad request, not
   found, unprocessable input, and content policy map to `MODEL_UNAVAILABLE`.
5. When every attempt is rejected, the gateway returns `MODEL_UNAVAILABLE`. The
   request left the process, so the operation is recorded `UNCERTAIN` and may
   not be replayed under the same key.
6. A retry logs a warning with the purpose, attempt number, error class, and
   backoff — never prompt text, retrieved snippets, or credentials.

## Consequences

A transient capacity error no longer fails an Assistant turn or an indexing
batch outright, at the cost of up to two extra provider requests per rejected
call. The bounded retry does not add an automatic route to another model, and it
does not change what an uncertain outcome means for callers.
