# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import time
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from secrets import token_urlsafe
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.database import engine
from dxos_ai.knowledge.access import ingestion_eligibility
from dxos_ai.knowledge.indexing import (
    INDEX_PROFILE,
    build_index_text,
    build_lexical_fields,
    normalize_lexical,
)
from dxos_ai.knowledge.parser import Chunk, split_text
from dxos_ai.knowledge.readiness import defer_ingestion, operation_state
from dxos_ai.knowledge.sources import package_original, private_original
from dxos_ai.models.gateway import EmbeddingResult, ModelError, ModelGateway, payload_size
from dxos_ai.models.registry import ModelPurpose, binding, model_lock
from dxos_ai.security.processing import ProcessingContext

LEASE_SECONDS = 300
MAX_ATTEMPTS = 3
BATCH_SIZE = 8
SLICE_SECONDS = 45
AMBIGUOUS = {"MAY_HAVE_SENT", "UNCERTAIN", "SUCCEEDED"}


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    token: UUID
    delegation: str
    target_revision: UUID
    embedding_attempt: int
    dimension: int

    def context(self, key: str, *, embedding: bool = False) -> ProcessingContext:
        return ProcessingContext(
            None, key, query=False, ingestion_job_id=self.job_id, ingestion_lease=self.token,
            expected_model_revision=self.target_revision if embedding else None,
        )


class ClaimLost(Exception):
    pass


class TargetChanged(Exception):
    pass


def embedding_key(job: UUID, target: UUID, attempt: int, ordinal: int) -> str:
    return f"ingest:{job}:embedding:{target}:{attempt}:{ordinal}"


def claim_job(job_id: UUID) -> Claim | None:
    token = uuid4()
    delegation = token_urlsafe(32)
    with Session(engine()) as session, session.begin():
        # Registry lock precedes job/document locks in every indexing transition.
        model_lock(session, shared=True)
        row = session.execute(text("""
            SELECT j.* FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.document_versions v ON v.id=j.version_id
            JOIN cap_ai.documents d ON d.id=v.document_id
            WHERE j.id=:job AND j.attempts<:max_attempts AND (
                (j.state='PENDING' AND (
                    j.dispatched_at IS NOT NULL OR j.next_dispatch_at<=clock_timestamp()
                )) OR (j.state='INDEXING' AND j.lease_until<=clock_timestamp())
            ) FOR UPDATE OF j,d
        """), {"job": job_id, "max_attempts": MAX_ATTEMPTS}).one_or_none()
        if row is None:
            return None
        target, code = ingestion_eligibility(session, row.version_id)
        if code is not None:
            defer_ingestion(session, job_id, row.version_id, code)
            return None
        attempt = row.embedding_attempt
        if row.target_embedding_revision != target:
            if session.scalar(text("SELECT cap_ai.embedding_attempt_uncertain(:job)"),
                              {"job": row.id}):
                settle_job(session, row, "FAILED", "MODEL_CALL_UNCERTAIN")
                return None
            if row.target_embedding_revision is not None:
                attempt += 1
        model = binding(session, ModelPurpose.EMBEDDING)
        session.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET state='INDEXING',
                lease_token=:token,lease_until=clock_timestamp() + make_interval(secs=>:lease),
                delegation_hash=:delegation,target_embedding_revision=:target,
                error_code=NULL,embedding_attempt=:attempt
            WHERE id=:job
        """), {
            "job": job_id, "token": token, "lease": LEASE_SECONDS, "target": target,
            "delegation": sha256(delegation.encode()).hexdigest(), "attempt": attempt,
        })
        session.execute(text("""
            UPDATE cap_ai.document_versions SET status='INDEXING',indexed_embedding_revision=NULL
            WHERE id=:id
        """), {"id": row.version_id})
        return Claim(job_id, token, delegation, target, attempt, model.dimension)


def read_original(claim: Claim):
    with Session(engine()) as session:
        row = session.execute(text("""
            SELECT d.title,d.file_id,v.sha256,v.size_bytes,v.media_type,v.artifact_ref
            FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.document_versions v ON v.id=j.version_id
            JOIN cap_ai.documents d ON d.id=v.document_id AND d.desired_version=v.id
            WHERE j.id=:job AND j.lease_token=:token AND j.lease_until>clock_timestamp()
              AND cap_ai.source_current(d.id,v.id)
        """), {"job": claim.job_id, "token": claim.token}).one_or_none()
    if row is None:
        raise ClaimLost
    return private_original(row, claim.delegation) if row.file_id else package_original(row)


def ingestion_pipeline():
    from haystack import Pipeline, component

    from dxos_ai.knowledge.parser import parse_document

    @component
    class Parse:
        @component.output_types(chunks=list[Chunk], picture=bytes | None)
        def run(self, claim: Claim, pictures: bool) -> dict:
            source = parse_document(read_original(claim), pictures=pictures)
            return {"chunks": source.chunks, "picture": source.picture}

    @component
    class Caption:
        @component.output_types(chunks=list[Chunk])
        def run(self, chunks: list[Chunk], picture: bytes | None, claim: Claim) -> dict:
            if picture:
                try:
                    caption = ModelGateway().vision(
                        picture, "Describe only the visible content for document indexing.",
                        claim.context(f"ingest:{claim.job_id}:vision"),
                    ).text
                    if caption:
                        # A derived caption is split at the same bounds as parser output,
                        # so staging can always represent it instead of truncating it.
                        chunks = [*chunks, *(
                            Chunk(piece, (), ("vlm-picture",), ())
                            for piece in split_text(caption)
                        )]
                except ModelError:
                    pass
            return {"chunks": chunks}

    pipeline = Pipeline()
    pipeline.add_component("parse", Parse())
    pipeline.add_component("caption", Caption())
    pipeline.connect("parse.chunks", "caption.chunks")
    pipeline.connect("parse.picture", "caption.picture")
    return pipeline


def locked_claim(session: Session, claim: Claim, *, require_target: bool = True):
    model_lock(session, shared=True)
    row = session.execute(text("""
        SELECT j.id,j.version_id,j.attempts,j.lease_until,v.chunk_count,d.id AS doc,
            d.title
        FROM cap_ai.ingestion_jobs j
        JOIN cap_ai.document_versions v ON v.id=j.version_id
        JOIN cap_ai.documents d ON d.id=v.document_id AND d.desired_version=v.id
        WHERE j.id=:job AND j.state='INDEXING' AND j.lease_token=:token
          AND j.target_embedding_revision=:target AND j.embedding_attempt=:attempt
        FOR UPDATE OF j,d
    """), {
        "job": claim.job_id, "token": claim.token, "target": claim.target_revision,
        "attempt": claim.embedding_attempt,
    }).one_or_none()
    if row is None or not session.scalar(text("""
        SELECT clock_timestamp()<:until AND cap_ai.source_current(:doc,:ver)
    """), {"until": row.lease_until, "doc": row.doc, "ver": row.version_id}):
        raise ClaimLost
    if require_target:
        model = binding(session, ModelPurpose.EMBEDDING)
        if model is None or (model.revision, model.dimension) != (
            claim.target_revision, claim.dimension,
        ):
            raise TargetChanged
    return row


def index_columns(title: str, chunk: Chunk) -> dict:
    """Stored search representation of one chunk: embedding input and lexical fields.

    The evidence body and the provenance are written unchanged; only this search
    representation depends on the document title and the section path.
    """
    lexical_title, lexical_headings, lexical_body = build_lexical_fields(title, chunk)
    return {
        "index_text": build_index_text(title, chunk),
        "chunk_type": chunk.kind,
        "lexical_title": lexical_title,
        "lexical_headings": lexical_headings,
        "lexical_body": lexical_body,
        "folded_title": normalize_lexical(lexical_title),
        "folded_headings": normalize_lexical(lexical_headings),
        "folded_body": normalize_lexical(lexical_body),
    }


def stage_chunks(claim: Claim, chunks: list[Chunk]) -> None:
    if not chunks:
        raise ValueError("No chunks to stage")
    with Session(engine()) as session, session.begin():
        row = locked_claim(session, claim)
        if row.chunk_count is not None:
            return
        session.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,chunk_type,
                lexical_title,lexical_headings,lexical_body,
                folded_title,folded_headings,folded_body
            ) VALUES (
                :version,:ordinal,:body,CAST(:provenance AS jsonb),:index_text,:chunk_type,
                :lexical_title,:lexical_headings,:lexical_body,
                :folded_title,:folded_headings,:folded_body
            )
        """), [
            {
                "version": row.version_id, "ordinal": ordinal, "body": chunk.text,
                "provenance": json.dumps({
                    "section_path": chunk.section_path, "element_ids": chunk.element_ids,
                    "pages": chunk.pages,
                }),
                **index_columns(row.title, chunk),
            }
            for ordinal, chunk in enumerate(chunks)
        ])
        # The current profile is published with the chunk count in the same transaction,
        # so a partially staged version is never eligible for search.
        session.execute(text("""
            UPDATE cap_ai.document_versions SET chunk_count=:count,index_profile=:profile
            WHERE id=:ver
        """), {"ver": row.version_id, "count": len(chunks), "profile": INDEX_PROFILE})


def persist_embedding_batch(claim: Claim, ordinals: list[int], result: EmbeddingResult) -> None:
    if (
        (result.revision, result.dimension) != (claim.target_revision, claim.dimension)
        or len(result.vectors) != len(ordinals)
        or any(len(v) != claim.dimension or not all(map(isfinite, v)) or not any(v)
               for v in result.vectors)
    ):
        raise ModelError("MODEL_CALL_UNCERTAIN")
    with Session(engine()) as session, session.begin():
        row = locked_claim(session, claim)
        session.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding=CAST(:vector AS public.vector),
                model_revision=:rev,dimension=:dim
            WHERE version_id=:ver AND ordinal=:ordinal
        """), [
            {"rev": claim.target_revision, "dim": claim.dimension, "ver": row.version_id,
             "ordinal": ordinal, "vector": str(vector)}
            for ordinal, vector in zip(ordinals, result.vectors, strict=True)
        ])


def finalize_embedding(claim: Claim) -> None:
    with Session(engine()) as session, session.begin():
        row = locked_claim(session, claim)
        _, code = ingestion_eligibility(session, row.version_id)
        if code is not None:
            defer_ingestion(session, row.id, row.version_id, code)
            return
        args = {
            "ver": row.version_id, "count": row.chunk_count, "rev": claim.target_revision,
            "dim": claim.dimension, "doc": row.doc, "job": row.id,
        }
        if not session.scalar(text(
            "SELECT cap_ai.embedding_complete(:ver,:count,:rev,:dim)"
        ), args):
            raise ValueError("Incomplete embedding")
        session.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',indexed_embedding_revision=:rev
            WHERE id=:ver
        """), args)
        activated = session.execute(text("""
            UPDATE cap_ai.documents SET active_version=:ver
            WHERE id=:doc AND cap_ai.source_current(id,:ver)
        """), args)
        if activated.rowcount != 1:
            raise ClaimLost
        vision_state = operation_state(session, f"ingest:{row.id}:vision", ModelPurpose.VLM)
        warning = "MODEL_CALL_UNCERTAIN" if vision_state in {"MAY_HAVE_SENT", "UNCERTAIN"} else None
        session.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET state='READY',error_code=:warning,
                lease_token=NULL,lease_until=NULL,delegation_hash=NULL WHERE id=:job
        """), args | {"warning": warning})


def settle_job(session: Session, row, state: str, code: str, *, failure=0, generation=0):
    session.execute(text("""
        UPDATE cap_ai.ingestion_jobs SET state=:state,error_code=:code,
            attempts=attempts+:failure,embedding_attempt=embedding_attempt+:generation,
            lease_token=NULL,lease_until=NULL,delegation_hash=NULL,
            publish_attempts=0,dispatched_at=NULL,
            next_dispatch_at=clock_timestamp()+make_interval(secs=>:delay)
        WHERE id=:job
    """), {
        "job": row.id, "state": state, "code": code, "failure": failure,
        "generation": generation, "delay": 5 * 2 ** row.attempts,
    })
    session.execute(text("""
        UPDATE cap_ai.document_versions SET status=:state,indexed_embedding_revision=NULL
        WHERE id=:ver
    """), {"ver": row.version_id, "state": state})


def release_claim(
    claim: Claim, code: str | None, *, failure=False, retry=True, new_attempt=False,
) -> None:
    try:
        with Session(engine()) as session, session.begin():
            row = locked_claim(session, claim, require_target=False)
            if not failure:
                defer_ingestion(session, row.id, row.version_id, code)
                if new_attempt:
                    session.execute(text("""
                        UPDATE cap_ai.ingestion_jobs SET embedding_attempt=embedding_attempt+1
                        WHERE id=:job
                    """), {"job": row.id})
            else:
                state = "PENDING" if retry and row.attempts + 1 < MAX_ATTEMPTS else "FAILED"
                settle_job(session, row, state, code, failure=1, generation=int(new_attempt))
    except ClaimLost:
        pass


def process_ingestion(job_id: UUID) -> None:
    claim = claim_job(job_id)
    if claim is None:
        return
    try:
        with Session(engine()) as session, session.begin():
            row = locked_claim(session, claim)
            pictures = row.chunk_count is None and binding(session, ModelPurpose.VLM) is not None
        if row.chunk_count is None:
            chunks = ingestion_pipeline().run({
                "parse": {"claim": claim, "pictures": pictures}, "caption": {"claim": claim},
            })["caption"]["chunks"]
            stage_chunks(claim, chunks)
        embed_staged(claim)
    except ClaimLost:
        return
    except TargetChanged:
        release_claim(claim, "MODEL_UNAVAILABLE")
    except ValueError:
        release_claim(claim, "SOURCE_OR_PARSE_UNAVAILABLE", failure=True, retry=False)
    except Exception:
        release_claim(claim, "INGESTION_UNAVAILABLE", failure=True)


def embed_staged(claim: Claim) -> None:
    with Session(engine()) as session, session.begin():
        row = locked_claim(session, claim)
        chunks = session.execute(text("""
            SELECT ordinal,COALESCE(index_text,body) AS embed_text,
                embedding IS NOT NULL AND public.vector_norm(embedding)>0
                AND model_revision=:rev AND dimension=:dim AS compatible
            FROM cap_ai.document_chunks WHERE version_id=:ver ORDER BY ordinal
        """), {"ver": row.version_id, "rev": claim.target_revision, "dim": claim.dimension}).all()
    deadline = time.monotonic() + SLICE_SECONDS
    for offset in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[offset:offset+BATCH_SIZE]
        if all(chunk.compatible for chunk in batch):
            continue
        if time.monotonic() >= deadline:
            release_claim(claim, None)
            return
        key = embedding_key(claim.job_id, claim.target_revision, claim.embedding_attempt, offset)
        with Session(engine()) as session, session.begin():
            locked_claim(session, claim)
            state = operation_state(session, key)
            # The batch is measured against the pinned target revision's own bound.
            model = binding(session, ModelPurpose.EMBEDDING)
            limit = model.input_chars if model is not None else 0
        payload = {"input": [chunk.embed_text for chunk in batch]}
        if state is None and payload_size(payload) > limit:
            # A batch this revision cannot accept is terminal and never sent.
            release_claim(claim, "EMBEDDING_INPUT_TOO_LARGE", failure=True, retry=False)
            return
        if state is None:
            try:
                result = ModelGateway().embed(
                    payload["input"], claim.context(key, embedding=True),
                )
                persist_embedding_batch(claim, [chunk.ordinal for chunk in batch], result)
                continue
            except TargetChanged:
                # A returned response rejected by the revision fence is a known discard.
                release_claim(claim, "MODEL_UNAVAILABLE", new_attempt=True)
                return
            except ModelError as error:
                with Session(engine()) as session:
                    state = operation_state(session, key)
                    target, wait = ingestion_eligibility(session, row.version_id)
                if state not in AMBIGUOUS and (
                    wait is not None or target != claim.target_revision
                ):
                    release_claim(
                        claim, wait or "MODEL_UNAVAILABLE", new_attempt=state == "FAILED_UNSENT",
                    )
                    return
                if str(error) == "MODEL_CALL_UNCERTAIN":
                    state = "UNCERTAIN"
        if state == "FAILED_UNSENT":
            release_claim(claim, "INGESTION_UNAVAILABLE", failure=True, new_attempt=True)
        else:
            release_claim(claim, "MODEL_CALL_UNCERTAIN", failure=True, retry=False)
        return
    finalize_embedding(claim)
