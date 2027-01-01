"""Private queue and evidence for GitHub-hosted submission browser checks."""
import json
import time
from functools import lru_cache

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from google.auth import jwt
from google.auth.exceptions import GoogleAuthError
from pydantic import BaseModel, Field
from starlette.responses import Response

from game_platform import game_traces
from game_platform.interactive_tutorial import InteractiveTutorial
from game_platform.pointer_scenarios import PointerRun
from game_platform.service import InvalidRequestError

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "https://buildplay.fun/game-test/browser-audit"
WORKFLOW = "yoav-zibin/course/.github/workflows/game-submission-browser.yml@refs/heads/main"
PENDING = "browser_audit_pending"
POINTER_PENDING = "browser_pointer_pending"
RESULT = "browser_audit_result"
SEED = 271828


def audit_ref(store, submission_id):
    return store.ref(game_traces.TRACE_KIND, "browser-audit:" + submission_id)


def edit_audit_ref(store, game_id, version, inputs_hash):
    return store.ref(game_traces.TRACE_KIND, f"browser-edit:{game_id}:{version}:{inputs_hash}")


def enqueue(store, row, *, body, version, runtime_schemas, pointer_scenarios=None):
    job = {
        "kind": PENDING, "submission_id": row["submission_id"], "inputs_hash": row["inputs_hash"],
        "game_id": body.get("game_id"), "version": version, "counts": body["allowed_player_counts"],
    }
    if runtime_schemas is not None:
        job["runtime_schemas"] = runtime_schemas
    if pointer_scenarios:
        job.update(kind=POINTER_PENDING, pointer_plan=game_traces.canonical_json(pointer_scenarios))
    store.raw_put(audit_ref(store, row["submission_id"]), job)
    if job["game_id"] is not None and not row.get("defer_publication"):
        store.raw_put(edit_audit_ref(store, job["game_id"], version, job["inputs_hash"]),
                      {"submission_id": row["submission_id"]})


def evidence(store, row, *, game_id, version=None):
    job = store.raw_get(audit_ref(store, row["id"])) if row else None
    if (not job or job["game_id"] != game_id
            or (version is not None and job["version"] != version)):
        return {"state": "missing"}
    plan = {"pointer_scenarios": json.loads(job["pointer_plan"])} if "pointer_plan" in job else {}
    if job["kind"] in {PENDING, POINTER_PENDING}:
        return {"state": "pending", "submission_id": row["id"], **plan}
    return {"state": job["state"], "submission_id": row["id"],
            **plan, "run_id": job["run_id"], **json.loads(job["report"])}


def status_for(store, body, *, game_id, version=None):
    inputs_hash = game_traces.inputs_hash(body.model_dump())
    if game_id is not None and version is not None:
        edit = store.raw_get(edit_audit_ref(store, game_id, version, inputs_hash))
        if edit is not None:
            return evidence(store, {"id": edit["submission_id"]}, game_id=game_id, version=version)
    row = game_traces.matching_submission(store, game_id, inputs_hash)
    if row:
        return evidence(store, row, game_id=game_id, version=version)
    return {"state": "missing"}


def assert_passed(platform, body, *, game_id, version):
    result = status_for(platform._store, body, game_id=game_id, version=version)
    status = result["state"]
    if status == "passed":
        return result["submission_id"]
    messages = {
        "missing": "Record the exact candidate for the browser audit in /game-test/submissions, or prepare an edit at /game-test/browser-audit/edits/{game_id}.",
        "pending": "The browser audit is queued. Check /game-test/status before publishing.",
        "failed": "The browser audit found an issue. Retrieve its private replay at /game-test/status, fix it, and record the updated candidate.",
    }
    raise InvalidRequestError(messages[status])


def candidate(store, job):
    row = store.raw_get(store.ref(game_traces.TRACE_KIND, job["submission_id"]))
    body = game_traces.load_submission_body(
        store, {**row, "id": job["submission_id"]},
    )
    lesson = body.get("interactive_tutorial")
    if lesson is not None:
        # Submission traces include defaults. Match the sparse published lesson.
        lesson = InteractiveTutorial.model_validate(lesson).model_dump(exclude_defaults=True)
    return {
        "submission_id": job["submission_id"], "inputs_hash": job["inputs_hash"],
        "pointer_scenarios": json.loads(job.get("pointer_plan", "[]")),
        "game": {
            "id": job["game_id"] or "submission-" + job["submission_id"],
            "version": job["version"], "name": body["name"], "description": body["description"],
            "renderer_type": "declarative", "code": body["client_code"],
            "server_code": body["server_code"], "declarative_ui": body["declarative_ui"],
            "all_state_public": body["all_state_public"], "allowed_player_counts": body["allowed_player_counts"],
            "public_rules_state": row.get("public_rules_state", False),
            "supported_match_kinds": body.get("supported_match_kinds"),
            "match_display": body.get("match_display"),
            **({"pass_and_play_handoff": body["pass_and_play_handoff"]} if "pass_and_play_handoff" in body else {}),
            "allows_join_mid_match": body["allows_join_mid_match"],
            "allows_leave_mid_match": body["allows_leave_mid_match"],
            "game_schemas": job["runtime_schemas"] if "runtime_schemas" in job else {
                kind: body["unit_tests"][kind + "_schema"] for kind in ("state", "view", "move")
            },
            "game_logic_rules": body["rules"], "game_ui_rules": body["ui_instructions"],
            "tutorial_html": body["tutorial"]["html"], "tutorial_text": body["tutorial"]["text"],
            "walkthrough": body.get("walkthrough"),
            **({"interactive_tutorial": lesson} if lesson is not None else {}),
            "translations": body["translations"], "created_at": row["created_at"].isoformat(),
            "updated_at": row["created_at"].isoformat(),
        },
    }


def _public_key(jwk):
    import base64

    def number(value):
        return int.from_bytes(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)), "big")

    return RSAPublicNumbers(number(jwk["e"]), number(jwk["n"])).public_key().public_bytes(
        encoding=serialization.Encoding.PEM, format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


@lru_cache(maxsize=1)
def _keys(time_bucket):
    response = httpx.get(ISSUER + "/.well-known/jwks", timeout=5)
    response.raise_for_status()
    return {item["kid"]: _public_key(item) for item in response.json()["keys"] if item["kty"] == "RSA"}


def worker_identity(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 8192:
        raise HTTPException(401, "GitHub Actions identity is required")
    try:
        keys = _keys(int(time.time()) // 300)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(503, "GitHub Actions identity could not be verified") from exc
    try:
        claims = jwt.decode(token, certs=keys, audience=AUDIENCE, clock_skew_in_seconds=15)
    except (ValueError, GoogleAuthError):
        raise HTTPException(403, "GitHub Actions identity was rejected") from None
    if (claims.get("iss") != ISSUER or claims.get("repository_id") != "1403659887"
            or claims.get("workflow_ref") != WORKFLOW or claims.get("ref") != "refs/heads/main"
            or claims.get("runner_environment") != "github-hosted"
            or claims.get("event_name") not in {"schedule", "workflow_dispatch"}
            or not str(claims.get("run_id", "")).isdigit()):
        raise HTTPException(403, "GitHub Actions workflow is not authorized")
    return str(claims["run_id"])


class BrowserStatusRequest(BaseModel):
    submission_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class BrowserRun(BaseModel):
    project: str
    players: int
    actions: int = Field(ge=0)
    moves: int = Field(ge=0)
    failed: bool


class BrowserReport(BaseModel):
    inputs_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    seed: int
    runs: list[BrowserRun] = Field(max_length=20)
    replays: list[dict] = Field(max_length=4)
    pointer_runs: list[PointerRun] = Field(default_factory=list, max_length=4)


def pointer_failed(job, runs):
    scenarios = json.loads(job.get("pointer_plan", "[]"))
    expected = {(project, index) for project in ("chromium", "mobile") for index in range(len(scenarios))}
    if len(runs) != len(expected) or {(run.project, run.scenario) for run in runs} != expected:
        raise HTTPException(422, "Incomplete pointer scenario matrix")
    for run in runs:
        count = len(scenarios[run.scenario]["steps"])
        if (len(run.points) > count or [point.step for point in run.points] != list(range(len(run.points)))
                or any(point.passed and (point.point is None or point.hit is not True) for point in run.points)
                or (run.error is None and (len(run.points) != count or not all(point.passed for point in run.points)))):
            raise HTTPException(422, "Invalid pointer scenario evidence")
    return any(run.error is not None for run in runs)


def available(job, now):
    return (job.get("kind") in {PENDING, POINTER_PENDING}
            and job.get("lease_until", 0) <= now and job.get("retry_after", 0) <= now)


def claim(store, submission_id, token, now, lease_seconds):
    ref = audit_ref(store, submission_id)
    with store.atomic():
        job = store.raw_get(ref)
        if not job or not available(job, now):
            return None
        leased = {**job, "lease_token": token, "lease_until": now + lease_seconds}
        store.raw_put(ref, leased)
        return leased


def defer(store, submission_id, token, now):
    ref = audit_ref(store, submission_id)
    with store.atomic():
        job = store.raw_get(ref)
        if not job or job["kind"] != PENDING or job.get("lease_token") != token:
            return
        attempts = job.get("attempts", 0) + 1
        job.pop("lease_token")
        job.pop("lease_until")
        job.update(attempts=attempts, retry_after=now + min(900, 30 * 2 ** min(attempts - 1, 5)))
        store.raw_put(ref, job)


def record_result(store, submission_id, report, run_id, *, lease_token=None):
    ref = audit_ref(store, submission_id)
    with store.atomic():
        job = store.raw_get(ref)
        if not job or job["inputs_hash"] != report.inputs_hash:
            raise HTTPException(409, "Audit inputs changed")
        if job["kind"] == RESULT:
            return
        now = time.time()
        if lease_token is not None:
            if job.get("lease_token") != lease_token or job.get("lease_until", 0) <= now:
                raise HTTPException(409, "Browser audit lease expired")
        elif not available(job, now):
            raise HTTPException(409, "Browser audit is reserved for the VM worker")
        expected = (set() if "pointer_plan" in job else
                    {(project, count) for project in ("chromium", "mobile") for count in job["counts"]})
        actual = {(run.project, run.players) for run in report.runs}
        if report.seed != SEED or actual != expected or len(report.runs) != len(expected):
            raise HTTPException(422, "Incomplete browser audit")
        payload = json.dumps(report.model_dump(exclude={"inputs_hash"}), ensure_ascii=False)
        if len(payload.encode("utf-8")) > 200_000:
            raise HTTPException(413, "Browser audit report is too large")
        baseline_failed = any(run.failed for run in report.runs)
        if baseline_failed != bool(report.replays):
            raise HTTPException(422, "Failed browser audit must include a replay")
        failed = pointer_failed(job, report.pointer_runs) or baseline_failed
        job.pop("lease_token", None)
        job.pop("lease_until", None)
        job.pop("retry_after", None)
        store.raw_put(ref, {**job, "kind": RESULT, "state": "failed" if failed else "passed",
                            "run_id": run_id, "report": payload})


def make_router(platform_dependency, require_local):
    router = APIRouter(prefix="/game-test/browser-audit", include_in_schema=False)

    def store_of(request, platform):
        state = request.app.state
        if (not (state.browser_audit_enabled or state.pointer_audit_enabled)
                or not game_traces.traces_supported(platform._store)):
            raise HTTPException(404, "Browser audit is disabled")
        return platform._store

    def job_enabled(request, job):
        state = request.app.state
        return state.pointer_audit_enabled if "pointer_plan" in job else state.browser_audit_enabled

    @router.post("/status", dependencies=[Depends(require_local)])
    def status(payload: BrowserStatusRequest, request: Request, platform=Depends(platform_dependency)):
        store = store_of(request, platform)
        row = game_traces.submission_by_id(store, payload.submission_id)
        job = store.raw_get(audit_ref(store, row["id"])) if row else None
        if job is None or not job_enabled(request, job):
            return {"state": "missing"}
        return evidence(store, row, game_id=job["game_id"])

    @router.get("/queue")
    def queue(request: Request, limit: int = Query(default=4, ge=1, le=48), pointer_only: bool = False,
              platform=Depends(platform_dependency), run_id=Depends(worker_identity)):
        store = store_of(request, platform)
        kinds = ([POINTER_PENDING] if request.app.state.pointer_audit_enabled else []) + (
            [PENDING] if request.app.state.browser_audit_enabled and not pointer_only else [])
        now = time.time()
        jobs = [job["submission_id"] for kind in kinds
                for doc in store._query(game_traces.TRACE_KIND, (("kind", "==", kind),), limit=limit)
                if available(job := doc.to_dict(), now)]
        return {"submissions": jobs[:limit]}

    @router.get("/jobs/{submission_id}")
    def job(submission_id: str, request: Request, platform=Depends(platform_dependency),
            run_id=Depends(worker_identity)):
        store = store_of(request, platform)
        row = store.raw_get(audit_ref(store, submission_id))
        if not row or not job_enabled(request, row) or not available(row, time.time()):
            raise HTTPException(404, "No available browser audit")
        return candidate(store, row)

    @router.put("/jobs/{submission_id}", status_code=204)
    def complete(submission_id: str, report: BrowserReport, request: Request,
                 platform=Depends(platform_dependency), run_id=Depends(worker_identity)):
        store = store_of(request, platform)
        job = store.raw_get(audit_ref(store, submission_id))
        if not job or not job_enabled(request, job):
            raise HTTPException(404, "No available browser audit")
        record_result(store, submission_id, report, run_id)
        return Response(status_code=204)

    return router
