// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package auth

import (
	"context"
	"encoding/json"
	"strings"
	"time"
)

// Subject is authenticated identity, without business-role or resource authority.
type Subject struct {
	UserID    string
	ExpiresAt time.Time
}

type SubjectVerifier interface {
	VerifySubject(context.Context, string) (Subject, error)
}

// NewSubjectVerifier shares the existing signature and JWKS implementation.
func NewSubjectVerifier(ctx context.Context, cfg VerifierConfig) (SubjectVerifier, error) {
	v, err := NewAuthenticator(ctx, cfg)
	if err != nil {
		return nil, err
	}
	return v.(*jwtVerifier), nil
}

func (v *jwtVerifier) VerifySubject(ctx context.Context, token string) (Subject, error) {
	payload, err := v.verifiedPayloadWithMaxAge(ctx, token, jwksCacheLifetime)
	if err != nil {
		return Subject{}, err
	}
	var c standardClaims
	if err = json.Unmarshal(payload, &c); err != nil {
		return Subject{}, err
	}
	if err = c.check(v.cfg); err != nil {
		return Subject{}, err
	}
	if err = ctx.Err(); err != nil {
		return Subject{}, err
	}
	return Subject{UserID: strings.ToLower(c.Sub), ExpiresAt: time.Unix(c.Exp, 0)}, nil
}

// strictAuthenticator shares signature and platform identity claim validation,
// but permits no stale key grace period on protected source routes.
type strictAuthenticator struct{ v *jwtVerifier }

func NewStrictAuthenticator(ctx context.Context, cfg VerifierConfig) (Authenticator, error) {
	a, err := NewAuthenticator(ctx, cfg)
	if err != nil {
		return nil, err
	}
	return strictAuthenticator{v: a.(*jwtVerifier)}, nil
}

func (s strictAuthenticator) Authenticate(ctx context.Context, token string) (*Principal, error) {
	return s.v.authenticateWithMaxAge(ctx, token, jwksCacheLifetime)
}
