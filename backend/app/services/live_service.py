"""Role 1 live pipeline service: single CPU worker, job queue, answer cache, run store.

Everything that calls ``run_pipeline`` goes through :class:`LiveService`:

- One worker thread runs one pipeline call at a time (the CPU can only run one
  Qwen3-4B generation at a time; see docs/work_plan.md section 2).
- A priority queue lets a single live question jump ahead of the remaining cases
  of a suite run, so the Test screen stays usable while a suite is running.
- Answers are cached by (normalized question, language hint, arm, config hash),
  in memory and, when Postgres is reachable, in the ``answers`` table.
- Runs and answers are written to the Role 1 ``runs``/``answers`` tables
  (db/migrations/002_role1_runs_and_answers.sql). Persistence is best-effort: if
  the database is down the service keeps working from memory.

The pipeline itself (``src/live_pipeline.py``) is loaded lazily inside the worker
thread with the frozen baseline ``ExperimentConfig`` (retrieval/model parameters
unchanged). Note that ``run_pipeline`` resolves the question language and passes
it to ``build_messages``, which appends a target-language directive that was not
present in the original frozen baseline prompts.
"""

from __future__ import annotations

import hashlib
import importlib.util
import itertools
import json
import logging
import os
import queue
import sys
import threading
import time
import unicodedata
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from backend.app.config import REPO_ROOT, get_settings

logger = logging.getLogger(__name__)

VALID_ARMS = ("A", "B", "C", "D")
MAX_QUESTION_CHARS = 2000
MAX_LANGUAGE_CHARS = 64
MEMORY_CACHE_SIZE = 512
DB_RETRY_SECONDS = 30.0

# Priorities for the worker queue (lower runs first).
PRIORITY_CONTROL = 0
PRIORITY_QUERY = 1
PRIORITY_SUITE_CASE = 2

# Zero-width joiner / non-joiner change how Indic scripts render and must be kept.
_KEEP_FORMAT_CHARS = {"\u200c", "\u200d"}

SUITES: dict[str, dict[str, str]] = {
    "baseline_50": {
        "name": "Baseline 50",
        "path": "test_queries.jsonl",
        "id_field": "qid",
        "question_field": "query",
    },
    "adversarial_dev_30": {
        "name": "Adversarial Dev 30",
        "path": "part_b/dev_cases.jsonl",
        "id_field": "case_id",
        "question_field": "question",
    },
    "adversarial_heldout_90": {
        "name": "Adversarial Held-out 90",
        "path": "part_b/heldout_cases.jsonl",
        "id_field": "case_id",
        "question_field": "question",
    },
}

Runner = Callable[..., dict[str, Any]]


class LiveServiceError(Exception):
    """Error with an HTTP status and a contract error code."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Input handling (Tamil, Tanglish and mixed-script safe)
# ---------------------------------------------------------------------------


def sanitize_text(value: str) -> str:
    """Remove characters that break storage or logging, keep every script intact.

    Control characters become spaces, lone surrogates and the BOM are dropped,
    and ZWJ/ZWNJ (meaningful in Tamil, Hindi, Kannada and Telugu) are kept. The
    text is otherwise passed to the pipeline unchanged, so it matches what the
    baseline saw for the same question.
    """
    out: list[str] = []
    for ch in value:
        cat = unicodedata.category(ch)
        if cat == "Cc":
            out.append(" ")
        elif cat == "Cs" or ch == "\ufeff":
            continue
        elif cat == "Cf" and ch not in _KEEP_FORMAT_CHARS:
            continue
        else:
            out.append(ch)
    return "".join(out).strip()


def validate_question(question: Any) -> str:
    if not isinstance(question, str):
        raise LiveServiceError(400, "invalid_request", "question must be a non-empty string")
    cleaned = sanitize_text(question)
    if not cleaned:
        raise LiveServiceError(400, "invalid_request", "question must be a non-empty string")
    if len(cleaned) > MAX_QUESTION_CHARS:
        raise LiveServiceError(
            400,
            "question_too_long",
            f"question must be at most {MAX_QUESTION_CHARS} characters",
        )
    return cleaned


def validate_language(language: Any) -> str | None:
    if language is None:
        return None
    if not isinstance(language, str):
        raise LiveServiceError(400, "invalid_request", "language must be a string or null")
    cleaned = sanitize_text(language)
    if not cleaned:
        return None
    if len(cleaned) > MAX_LANGUAGE_CHARS:
        raise LiveServiceError(
            400,
            "invalid_request",
            f"language must be at most {MAX_LANGUAGE_CHARS} characters",
        )
    return cleaned


def validate_arm(arm: Any) -> str:
    if arm is None:
        return "A"
    normalized = str(arm).upper()
    if not isinstance(arm, str) or normalized not in VALID_ARMS:
        raise LiveServiceError(
            400,
            "invalid_arm",
            f"Invalid arm '{normalized}'. Choose one of A, B, C or D.",
        )
    return normalized


def validate_fixes(fixes: Any) -> None:
    if fixes in (None, []):
        return
    raise LiveServiceError(
        501,
        "custom_fixes_not_supported",
        "Custom fixes are not implemented. Use arm A, B, C or D.",
    )


def cache_key(question: str, language: str | None, arm: str, config_hash: str) -> str:
    norm_q = " ".join(unicodedata.normalize("NFC", question).split())
    norm_lang = unicodedata.normalize("NFC", language).strip() if language else ""
    raw = json.dumps([norm_q, norm_lang, arm, config_hash], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def to_jsonable(value: Any) -> Any:
    """Convert pipeline output (may hold numpy scalars, tuples, Paths) into JSON types."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return to_jsonable(item())
        except Exception:
            pass
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            return to_jsonable(tolist())
        except Exception:
            pass
    return str(value)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _ensure_src_on_path() -> None:
    src = str(REPO_ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)


def _strip_machine_paths(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_machine_paths(v) for k, v in value.items() if k != "model_path"}
    return value


def check_live_readiness() -> dict[str, Any]:
    """Check whether live ML packages and local model weights are available without importing heavy libs."""
    required_pkgs = ("faiss", "sentence_transformers", "llama_cpp")
    missing_packages = [pkg for pkg in required_pkgs if importlib.util.find_spec(pkg) is None]

    missing_models: list[str] = []
    try:
        _ensure_src_on_path()
        from rag.config import ExperimentConfig

        cfg = ExperimentConfig()
        llm_path = Path(cfg.llm.model_path)
        if not llm_path.is_absolute():
            llm_path = REPO_ROOT / llm_path
        if not llm_path.is_file():
            missing_models.append(str(cfg.llm.model_file))
        embed_dir = REPO_ROOT / "models" / "bge-m3"
        if not embed_dir.is_dir():
            missing_models.append("models/bge-m3")
    except Exception:
        pass

    if missing_packages:
        hint = (
            f"Live LLM inference is off in lightweight mode (missing ML packages: {', '.join(missing_packages)}). "
            "To run live queries, download model weights with `python scripts/download_models.py` (~4.8 GB) and "
            "start with `INSTALL_PIPELINE_DEPS=1 docker compose up --build` (or run uvicorn inside your ML venv). "
            "Stored benchmark results are available immediately on Diagnose, Fix, and Report."
        )
    elif missing_models:
        hint = (
            f"ML packages are installed, but local model weights are missing ({', '.join(missing_models)}). "
            "Run `python scripts/download_models.py` (~4.8 GB) and restart to enable live queries. "
            "Stored benchmark results are available immediately on Diagnose, Fix, and Report."
        )
    else:
        hint = None

    return {
        "live_ready": not missing_packages and not missing_models,
        "missing_packages": missing_packages,
        "missing_models": missing_models,
        "setup_hint": hint,
    }


def compute_config_hash(semantic_mode: str) -> str:
    """Hash of the frozen experiment config, semantic mode, and verifier/repair code versions.

    Why include code versions? Answers persist in Postgres across restarts; tying the
    cache key to verifier/repair versions guarantees patched code never serves stale
    cached answers from an older build.
    """
    config: Any = None
    code_versions: dict[str, str | None] = {
        "verifier_version": None,
        "repair_version": None,
        "semantic_version": None,
    }
    try:
        _ensure_src_on_path()
        from rag.config import ExperimentConfig

        config = _strip_machine_paths(ExperimentConfig().to_dict())
    except Exception:  # pragma: no cover - only when src/ is missing
        config = None
    try:
        _ensure_src_on_path()
        from diagnose_fix.repair import REPAIR_VERSION
        from diagnose_fix.semantic import SEMANTIC_VERSION
        from diagnose_fix.verifier import HYBRID_VERIFIER_VERSION, VERIFIER_VERSION

        code_versions = {
            "verifier_version": (
                HYBRID_VERIFIER_VERSION if semantic_mode == "hybrid" else VERIFIER_VERSION
            ),
            "repair_version": REPAIR_VERSION,
            "semantic_version": SEMANTIC_VERSION if semantic_mode == "hybrid" else None,
        }
    except Exception:  # pragma: no cover - fallback when diagnose_fix isn't importable
        pass
    raw = json.dumps(
        {"config": config, "semantic_mode": semantic_mode, "code_versions": code_versions},
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def resolve_language(question: str, language: str | None) -> str | None:
    """Canonical language label the pipeline will use (for display only)."""
    try:
        _ensure_src_on_path()
        from diagnose_fix.language import detect_language

        return detect_language(question, language)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Suites
# ---------------------------------------------------------------------------


def load_suite_cases(suite_id: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Load suite questions. Ground-truth fields are never read into the case."""
    suite = SUITES.get(suite_id)
    if suite is None:
        raise LiveServiceError(
            400,
            "invalid_suite",
            f"Unknown suite '{suite_id}'. Choose one of {', '.join(SUITES)}.",
        )
    path = get_settings().data_dir / suite["path"]
    if not path.is_file():
        raise LiveServiceError(
            404, "suite_not_available", f"Suite file for '{suite_id}' is not present in data/."
        )
    cases: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            question = row.get(suite["question_field"])
            if not isinstance(question, str) or not question.strip():
                continue
            cases.append(
                {
                    "case_id": str(row.get(suite["id_field"]) or f"case-{len(cases) + 1}"),
                    "question": question,
                    "language": row.get("language_label"),
                }
            )
            if limit is not None and len(cases) >= limit:
                break
    return cases


# ---------------------------------------------------------------------------
# Persistence (best-effort Postgres)
# ---------------------------------------------------------------------------


class LiveStore:
    """Writes runs/answers to Postgres; silently disabled when the DB is unreachable."""

    def __init__(self, database_url: str, enabled: bool):
        self.database_url = database_url
        self.enabled = enabled
        self._schema_ready = False
        self._down_until = 0.0
        self._lock = threading.Lock()

    def _connect(self):
        if not self.enabled or time.monotonic() < self._down_until:
            return None
        try:
            import psycopg
        except ImportError:
            self.enabled = False
            return None
        try:
            conn = psycopg.connect(self.database_url, connect_timeout=2, autocommit=True)
        except Exception as exc:
            logger.warning("live store: database unavailable (%s)", type(exc).__name__)
            self._down_until = time.monotonic() + DB_RETRY_SECONDS
            return None
        if not self._schema_ready:
            try:
                sql = (REPO_ROOT / "db" / "migrations" / "002_role1_runs_and_answers.sql").read_text(
                    encoding="utf-8"
                )
                with conn.cursor() as cur:
                    cur.execute(sql)
                self._schema_ready = True
            except Exception as exc:
                logger.warning("live store: could not ensure schema (%s)", exc)
                conn.close()
                self._down_until = time.monotonic() + DB_RETRY_SECONDS
                return None
        return conn

    def _execute(self, sql: str, params: tuple, fetch: str | None = None) -> Any:
        with self._lock:
            conn = self._connect()
            if conn is None:
                return None
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    if fetch == "one":
                        return cur.fetchone()
                    if fetch == "all":
                        return cur.fetchall()
                    return True
            except Exception as exc:
                logger.warning("live store: query failed (%s)", exc)
                return None
            finally:
                conn.close()

    def save_run(self, run: "RunState") -> None:
        self._execute(
            """
            INSERT INTO runs (id, kind, suite_id, arm, status, total_cases, completed_cases,
                              config_hash, error, created_at, started_at, finished_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                status = EXCLUDED.status,
                completed_cases = EXCLUDED.completed_cases,
                error = EXCLUDED.error,
                started_at = EXCLUDED.started_at,
                finished_at = EXCLUDED.finished_at
            """,
            (
                run.run_id,
                run.kind,
                run.suite_id,
                run.arm,
                run.status,
                run.total_cases,
                run.completed_cases,
                run.config_hash,
                run.error,
                run.created_at,
                run.started_at,
                run.finished_at,
            ),
        )

    def save_answer(
        self, run_id: str, case_id: str | None, key: str, response: dict[str, Any]
    ) -> None:
        self._execute(
            """
            INSERT INTO answers (run_id, case_id, question, language, arm, status, raw_answer,
                                 repaired_answer, abstained, verifier_action, verifier_reason,
                                 repair_reason, citations, retrieved_doc_ids, latency_s,
                                 source, cache_key, response)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s,
                    'live', %s, %s::jsonb)
            """,
            (
                run_id,
                case_id,
                response.get("question") or "",
                response.get("language"),
                response.get("arm") or "A",
                "ok" if response.get("status") == "ok" else "error",
                response.get("answer") or "",
                response.get("repaired_answer") or "",
                bool(response.get("abstained")),
                response.get("verifier_action") or "error",
                response.get("verifier_reason") or "",
                response.get("repair_reason") or "",
                json.dumps(response.get("citations") or [], ensure_ascii=False),
                json.dumps(response.get("retrieved_doc_ids") or [], ensure_ascii=False),
                response.get("latency_s"),
                key,
                json.dumps(response, ensure_ascii=False),
            ),
        )

    def lookup_cache(self, key: str) -> dict[str, Any] | None:
        row = self._execute(
            """
            SELECT response FROM answers
            WHERE cache_key = %s AND status = 'ok'
            ORDER BY created_at DESC LIMIT 1
            """,
            (key,),
            fetch="one",
        )
        if not row:
            return None
        payload = row[0]
        if isinstance(payload, str):
            payload = json.loads(payload)
        return payload if isinstance(payload, dict) else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._execute(
            """
            SELECT id, kind, suite_id, arm, status, total_cases, completed_cases, config_hash,
                   error, created_at, started_at, finished_at
            FROM runs ORDER BY created_at DESC LIMIT %s
            """,
            (limit,),
            fetch="all",
        )
        return [self._run_row(r) for r in rows or []]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._execute(
            """
            SELECT id, kind, suite_id, arm, status, total_cases, completed_cases, config_hash,
                   error, created_at, started_at, finished_at
            FROM runs WHERE id = %s
            """,
            (run_id,),
            fetch="one",
        )
        if not row:
            return None
        run = self._run_row(row)
        answers = self._execute(
            "SELECT case_id, response FROM answers WHERE run_id = %s ORDER BY id",
            (run_id,),
            fetch="all",
        )
        run["answers"] = [
            answer_row(case_id, json.loads(resp) if isinstance(resp, str) else resp, False)
            for case_id, resp in answers or []
        ]
        return run

    @staticmethod
    def _run_row(row: tuple) -> dict[str, Any]:
        (rid, kind, suite_id, arm, status, total, completed, chash, error, created, started, finished) = row
        return {
            "run_id": rid,
            "kind": kind,
            "suite_id": suite_id,
            "arm": arm,
            "status": status,
            "stage": None,
            "total_cases": total,
            "completed_cases": completed,
            "config_hash": chash,
            "error": error,
            "created_at": _iso(created),
            "started_at": _iso(started),
            "finished_at": _iso(finished),
            "source": "live",
        }


# ---------------------------------------------------------------------------
# State objects
# ---------------------------------------------------------------------------


def answer_row(case_id: str | None, response: dict[str, Any], cache_hit: bool) -> dict[str, Any]:
    """Compact per-case row for suite progress (no retrieved document text)."""
    return {
        "case_id": case_id,
        "question": response.get("question"),
        "language": response.get("language"),
        "status": response.get("status"),
        "answer": response.get("answer"),
        "repaired_answer": response.get("repaired_answer"),
        "abstained": bool(response.get("abstained")),
        "verifier_action": response.get("verifier_action"),
        "repair_reason": response.get("repair_reason"),
        "citations": response.get("citations") or [],
        "latency_s": response.get("latency_s"),
        "cache_hit": bool(cache_hit or response.get("cache_hit")),
    }


@dataclass
class QueryJob:
    job_id: str
    question: str
    language: str | None
    arm: str
    key: str
    run_id: str
    status: str = "queued"  # queued | running | done | error
    stage: str = "queued"
    created_at: datetime = field(default_factory=_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    done_event: threading.Event = field(default_factory=threading.Event)

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "run_id": self.run_id,
            "status": self.status,
            "stage": self.stage,
            "question": self.question,
            "language": self.language,
            "arm": self.arm,
            "created_at": _iso(self.created_at),
            "started_at": _iso(self.started_at),
            "finished_at": _iso(self.finished_at),
            "result": self.result,
            "error": self.error,
        }


@dataclass
class RunState:
    run_id: str
    kind: str
    suite_id: str | None
    arm: str
    config_hash: str
    cases: list[dict[str, Any]] = field(default_factory=list)
    status: str = "queued"  # queued | running | done | error | cancelled
    stage: str | None = "queued"
    current_case_id: str | None = None
    completed_cases: int = 0
    error: str | None = None
    cancel_requested: bool = False
    created_at: datetime = field(default_factory=_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    answers: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_cases(self) -> int:
        return len(self.cases)

    def to_dict(self, include_answers: bool = True) -> dict[str, Any]:
        ok = sum(1 for a in self.answers if a.get("status") == "ok")
        payload: dict[str, Any] = {
            "run_id": self.run_id,
            "kind": self.kind,
            "suite_id": self.suite_id,
            "arm": self.arm,
            "status": self.status,
            "stage": self.stage,
            "current_case_id": self.current_case_id,
            "total_cases": self.total_cases,
            "completed_cases": self.completed_cases,
            "progress": (self.completed_cases / self.total_cases) if self.total_cases else 0.0,
            "counts": {
                "ok": ok,
                "error": len(self.answers) - ok,
                "abstained": sum(1 for a in self.answers if a.get("abstained")),
                "flagged": sum(1 for a in self.answers if a.get("verifier_action") == "flag"),
                "cache_hits": sum(1 for a in self.answers if a.get("cache_hit")),
            },
            "config_hash": self.config_hash,
            "error": self.error,
            "created_at": _iso(self.created_at),
            "started_at": _iso(self.started_at),
            "finished_at": _iso(self.finished_at),
            "source": "live",
        }
        if include_answers:
            payload["answers"] = list(self.answers)
        return payload


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class LiveService:
    def __init__(
        self,
        runner: Runner | None = None,
        *,
        semantic_mode: str | None = None,
        persist: bool | None = None,
        database_url: str | None = None,
    ):
        self.semantic_mode = (
            semantic_mode or os.environ.get("LIVE_SEMANTIC_MODE", "hybrid")
        ).lower()
        if persist is None:
            persist = os.environ.get("LIVE_PERSIST", "1") not in {"0", "false", "no"}
        self.store = LiveStore(database_url or get_settings().database_url, persist)
        self.config_hash = compute_config_hash(self.semantic_mode)

        self._runner: Runner | None = runner
        self._pipeline_info: dict[str, Any] | None = {"backend": "injected"} if runner else None
        self._load_error: str | None = None
        self._loading = False

        self._queue: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = itertools.count()
        self._lock = threading.RLock()
        self._jobs: OrderedDict[str, QueryJob] = OrderedDict()
        self._runs: OrderedDict[str, RunState] = OrderedDict()
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._busy = False
        self._worker: threading.Thread | None = None

    # -- pipeline loading --------------------------------------------------

    def _load_runner(self) -> Runner:
        if self._runner is not None:
            return self._runner
        self._loading = True
        try:
            _ensure_src_on_path()
            import live_pipeline
            from rag.config import ExperimentConfig

            index_dir = os.environ.get("LIVE_INDEX_DIR", str(get_settings().artifacts_dir / "index"))
            pipeline = live_pipeline.initialize_pipeline(
                ExperimentConfig(), index_dir, semantic_mode=self.semantic_mode
            )
            self._pipeline_info = to_jsonable(pipeline.info())
            self._runner = live_pipeline.run_pipeline
            self._load_error = None
            return self._runner
        except Exception as exc:
            self._load_error = f"{type(exc).__name__}: {exc}"
            logger.exception("live pipeline failed to load")
            readiness = check_live_readiness()
            if isinstance(exc, (ModuleNotFoundError, FileNotFoundError)) and readiness["setup_hint"]:
                friendly_msg = readiness["setup_hint"]
            else:
                friendly_msg = (
                    "Pipeline is not initialized. Call initialize_pipeline(cfg, index_dir) at startup. "
                    f"Load error: {self._load_error}"
                )
            raise LiveServiceError(
                503,
                "pipeline_not_initialized",
                friendly_msg,
            ) from exc
        finally:
            self._loading = False

    def preload(self) -> None:
        """Queue a pipeline load so the first live question doesn't pay the load time."""
        self._submit(PRIORITY_CONTROL, self._safe_preload)

    def _safe_preload(self) -> None:
        try:
            self._load_runner()
        except LiveServiceError:
            pass

    # -- worker ------------------------------------------------------------

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._worker_loop, name="live-pipeline-worker", daemon=True
                )
                self._worker.start()

    def _submit(self, priority: int, task: Callable[[], None]) -> None:
        self._queue.put((priority, next(self._seq), task))
        self._ensure_worker()

    def _worker_loop(self) -> None:
        while True:
            _, _, task = self._queue.get()
            self._busy = True
            try:
                task()
            except Exception:  # pragma: no cover - tasks handle their own errors
                logger.exception("live worker task crashed")
            finally:
                self._busy = False
                self._queue.task_done()

    def _call_pipeline(
        self, question: str, language: str | None, arm: str, on_stage: Callable[[str], None]
    ) -> dict[str, Any]:
        runner = self._load_runner()
        try:
            result = runner(question=question, language=language, arm=arm, fixes=None, on_stage=on_stage)
        except ValueError as exc:
            raise LiveServiceError(400, "invalid_request", str(exc)) from exc
        except NotImplementedError as exc:
            raise LiveServiceError(501, "custom_fixes_not_supported", str(exc)) from exc
        except RuntimeError as exc:
            raise LiveServiceError(503, "pipeline_not_initialized", str(exc)) from exc
        if not isinstance(result, dict):
            raise LiveServiceError(500, "pipeline_error", "run_pipeline returned a non-dict result")
        return to_jsonable(result)

    # -- cache -------------------------------------------------------------

    def _cache_get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
                return dict(hit)
        stored = self.store.lookup_cache(key)
        if stored is not None:
            self._cache_put(key, stored)
            return dict(stored)
        return None

    def _cache_put(self, key: str, response: dict[str, Any]) -> None:
        if response.get("status") != "ok":
            return
        with self._lock:
            self._cache[key] = dict(response)
            self._cache.move_to_end(key)
            while len(self._cache) > MEMORY_CACHE_SIZE:
                self._cache.popitem(last=False)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _decorate(
        self, response: dict[str, Any], *, cache_hit: bool, run_id: str, question: str, language: str | None
    ) -> dict[str, Any]:
        out = dict(response)
        out["source"] = "live"
        out["cache_hit"] = cache_hit
        out["run_id"] = run_id
        out["config_hash"] = self.config_hash
        out.setdefault("resolved_language", resolve_language(question, language))
        return out

    # -- single live query -------------------------------------------------

    def submit_query(self, question: Any, language: Any = None, arm: Any = "A", fixes: Any = None) -> QueryJob:
        clean_q = validate_question(question)
        clean_lang = validate_language(language)
        clean_arm = validate_arm(arm)
        validate_fixes(fixes)

        key = cache_key(clean_q, clean_lang, clean_arm, self.config_hash)
        job = QueryJob(
            job_id=f"q_{uuid.uuid4().hex[:12]}",
            question=clean_q,
            language=clean_lang,
            arm=clean_arm,
            key=key,
            run_id="",
        )

        cached = self._cache_get(key)
        if cached is not None:
            job.run_id = str(cached.get("run_id") or "")
            job.result = self._decorate(
                cached, cache_hit=True, run_id=job.run_id, question=clean_q, language=clean_lang
            )
            # Echo this request's inputs, as the contract requires.
            job.result["question"] = clean_q
            job.result["language"] = clean_lang
            job.status = "done"
            job.stage = "complete"
            job.started_at = job.finished_at = _now()
            job.done_event.set()
            self._remember_job(job)
            return job

        run = RunState(
            run_id=f"live_query_{_now().strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:6]}",
            kind="query",
            suite_id=None,
            arm=clean_arm,
            config_hash=self.config_hash,
            cases=[{"case_id": None, "question": clean_q, "language": clean_lang}],
        )
        job.run_id = run.run_id
        with self._lock:
            self._runs[run.run_id] = run
        self._remember_job(job)
        self.store.save_run(run)
        self._submit(PRIORITY_QUERY, lambda: self._run_query_job(job, run))
        return job

    def _remember_job(self, job: QueryJob) -> None:
        with self._lock:
            self._jobs[job.job_id] = job
            while len(self._jobs) > 500:
                self._jobs.popitem(last=False)

    def _run_query_job(self, job: QueryJob, run: RunState) -> None:
        job.status = run.status = "running"
        job.started_at = run.started_at = _now()
        job.stage = run.stage = "loading_pipeline" if self._runner is None else "retrieving_generating"
        self.store.save_run(run)

        def on_stage(stage: str) -> None:
            job.stage = run.stage = stage

        try:
            response = self._call_pipeline(job.question, job.language, job.arm, on_stage)
        except LiveServiceError as exc:
            job.status = run.status = "error"
            job.stage = run.stage = "error"
            job.error = {"code": exc.code, "message": exc.message, "http_status": str(exc.status_code)}
            run.error = exc.message
            job.finished_at = run.finished_at = _now()
            self.store.save_run(run)
            job.done_event.set()
            return

        result = self._decorate(
            response, cache_hit=False, run_id=run.run_id, question=job.question, language=job.language
        )
        self._cache_put(job.key, result)
        self.store.save_answer(run.run_id, None, job.key, result)

        ok = result.get("status") == "ok"
        job.result = result
        job.status = "done" if ok else "error"
        if not ok:
            job.error = {
                "code": "pipeline_error",
                "message": str(result.get("verifier_reason") or "pipeline error"),
                "http_status": "500",
            }
        run.status = "done" if ok else "error"
        run.error = None if ok else job.error["message"]
        run.completed_cases = 1
        run.answers = [answer_row(None, result, False)]
        job.stage = run.stage = "complete" if ok else "error"
        job.finished_at = run.finished_at = _now()
        self.store.save_run(run)
        job.done_event.set()

    def get_job(self, job_id: str) -> QueryJob:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise LiveServiceError(404, "job_not_found", f"Query job '{job_id}' was not found.")
        return job

    def queue_position(self, job: QueryJob) -> int:
        """Number of live questions queued ahead of this one (suite cases excluded)."""
        if job.status != "queued":
            return 0
        with self._lock:
            ahead = [
                j for j in self._jobs.values()
                if j.status == "queued" and j.created_at < job.created_at
            ]
        return len(ahead)

    # -- suite runs --------------------------------------------------------

    def start_suite_run(
        self, suite_id: Any, arm: Any = "A", limit: Any = None, fixes: Any = None
    ) -> RunState:
        if not isinstance(suite_id, str) or not suite_id:
            raise LiveServiceError(400, "invalid_request", "suite_id must be a non-empty string")
        clean_arm = validate_arm(arm)
        validate_fixes(fixes)
        if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 1):
            raise LiveServiceError(400, "invalid_request", "limit must be a positive integer or null")
        cases = load_suite_cases(suite_id, limit)
        if not cases:
            raise LiveServiceError(404, "suite_not_available", f"Suite '{suite_id}' has no cases.")

        run = RunState(
            run_id=f"live_{suite_id}_{clean_arm}_{_now().strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:4]}",
            kind="suite",
            suite_id=suite_id,
            arm=clean_arm,
            config_hash=self.config_hash,
            cases=cases,
        )
        with self._lock:
            self._runs[run.run_id] = run
        self.store.save_run(run)
        self._submit(PRIORITY_SUITE_CASE, lambda: self._run_suite_case(run, 0))
        return run

    def _finish_run(self, run: RunState, status: str, error: str | None = None) -> None:
        run.status = status
        run.stage = status if status != "done" else "complete"
        run.current_case_id = None
        run.error = error
        run.finished_at = _now()
        self.store.save_run(run)

    def _run_suite_case(self, run: RunState, index: int) -> None:
        if run.cancel_requested:
            self._finish_run(run, "cancelled")
            return
        if index >= run.total_cases:
            self._finish_run(run, "done")
            return
        if run.started_at is None:
            run.started_at = _now()
        run.status = "running"
        case = run.cases[index]
        run.current_case_id = case["case_id"]
        run.stage = "retrieving_generating"

        key = cache_key(case["question"], case["language"], run.arm, self.config_hash)
        cached = self._cache_get(key)
        if cached is not None:
            result = self._decorate(
                cached, cache_hit=True, run_id=run.run_id, question=case["question"], language=case["language"]
            )
            cache_hit = True
        else:
            def on_stage(stage: str) -> None:
                run.stage = stage

            try:
                response = self._call_pipeline(case["question"], case["language"], run.arm, on_stage)
            except LiveServiceError as exc:
                if exc.code == "pipeline_not_initialized":
                    self._finish_run(run, "error", exc.message)
                    return
                response = {
                    "status": "error",
                    "question": case["question"],
                    "language": case["language"],
                    "arm": run.arm,
                    "verifier_action": "error",
                    "verifier_reason": exc.message,
                }
            result = self._decorate(
                response, cache_hit=False, run_id=run.run_id, question=case["question"], language=case["language"]
            )
            self._cache_put(key, result)
            cache_hit = False

        self.store.save_answer(run.run_id, case["case_id"], key, result)
        run.answers.append(answer_row(case["case_id"], result, cache_hit))
        run.completed_cases = index + 1
        self.store.save_run(run)
        # Re-queue the next case so live questions submitted meanwhile run first.
        self._submit(PRIORITY_SUITE_CASE, lambda: self._run_suite_case(run, index + 1))

    def cancel_run(self, run_id: str) -> RunState:
        with self._lock:
            run = self._runs.get(run_id)
        if run is None:
            raise LiveServiceError(404, "run_not_found", f"Live run '{run_id}' was not found.")
        if run.status in {"queued", "running"}:
            run.cancel_requested = True
            run.stage = "cancelling"
        return run

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
        if run is not None:
            return run.to_dict()
        stored = self.store.get_run(run_id)
        if stored is not None:
            return stored
        raise LiveServiceError(404, "run_not_found", f"Live run '{run_id}' was not found.")

    def list_live_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            memory = [r.to_dict(include_answers=False) for r in reversed(self._runs.values())]
        seen = {r["run_id"] for r in memory}
        stored = [r for r in self.store.list_runs(limit) if r["run_id"] not in seen]
        merged = memory + stored
        merged.sort(key=lambda r: r.get("created_at") or "", reverse=True)
        return merged[:limit]

    # -- status ------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        with self._lock:
            queued_queries = sum(1 for j in self._jobs.values() if j.status == "queued")
            active_runs = sum(1 for r in self._runs.values() if r.kind == "suite" and r.status in {"queued", "running"})
        if self._runner is not None:
            readiness = {
                "live_ready": True,
                "missing_packages": [],
                "missing_models": [],
                "setup_hint": None,
            }
        else:
            readiness = check_live_readiness()
        return {
            "pipeline_loaded": self._runner is not None,
            "pipeline_loading": self._loading,
            "load_error": self._load_error,
            "pipeline_info": self._pipeline_info,
            "semantic_mode": self.semantic_mode,
            "config_hash": self.config_hash,
            "worker_busy": self._busy,
            "queued_queries": queued_queries,
            "active_suite_runs": active_runs,
            "cache_entries": len(self._cache),
            "persistence_enabled": self.store.enabled,
            **readiness,
        }


_service: LiveService | None = None
_service_lock = threading.Lock()


def get_live_service() -> LiveService:
    global _service
    with _service_lock:
        if _service is None:
            _service = LiveService()
        return _service


def set_live_service(service: LiveService | None) -> None:
    """Replace the process-wide service (used by tests to inject a fake runner)."""
    global _service
    with _service_lock:
        _service = service
