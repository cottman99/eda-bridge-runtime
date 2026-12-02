"""Version-locked SQLite FTS5 SDK symbol index: bounded, source-only, zero imports."""

from __future__ import annotations

import ast
import contextlib
import hashlib
import os
import re
import sqlite3
import tempfile
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .connections import runtime_home

SYMBOL_INDEX_SCHEMA_VERSION = 2
MAX_INDEX_FILES = 4000
MAX_FILE_BYTES = 1_048_576
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _default_cache_dir() -> Path:
    return runtime_home() / "symbol-indexes"


def _collect_source_files(roots: Sequence[Path]) -> tuple[list[tuple[Path, Path]], bool]:
    files: list[tuple[Path, Path]] = []
    seen: set[str] = set()
    truncated = False
    for root in roots:
        if root.is_file():
            if root.suffix in {".py", ".pyi"}:
                key = os.path.normcase(str(root))
                if key not in seen:
                    seen.add(key)
                    if len(files) >= MAX_INDEX_FILES:
                        truncated = True
                        break
                    files.append((root.parent, root))
            continue
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix not in {".py", ".pyi"}:
                continue
            key = os.path.normcase(str(path))
            if key in seen:
                continue
            seen.add(key)
            if len(files) >= MAX_INDEX_FILES:
                truncated = True
                break
            files.append((root, path))
        if truncated:
            break
    return files, truncated


def _roots_fingerprint(
    roots: Sequence[Path], files: Sequence[tuple[Path, Path]], version: Any
) -> str:
    h = hashlib.sha256()
    h.update(f"schema={SYMBOL_INDEX_SCHEMA_VERSION}\0ver={version or ''}\0".encode())
    for r in roots:
        h.update(f"root={os.path.normcase(str(r))}\n".encode())
    latest_mtime = 0
    total_size = 0
    for _root, path in files:
        try:
            st = path.stat()
        except OSError:
            continue
        latest_mtime = max(latest_mtime, st.st_mtime_ns)
        total_size += st.st_size
    h.update(f"count={len(files)}\0size={total_size}\0mtime={latest_mtime}".encode())
    return h.hexdigest()


def _module_name(root: Path, path: Path) -> str:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return path.stem
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join([root.name, *parts]) if parts else root.name


def _extract_file_symbols(root: Path, path: Path) -> list[dict[str, Any]]:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return []
        raw = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(raw)
    except (OSError, SyntaxError):
        return []
    sha = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()
    mod = _module_name(root, path)
    out: list[dict[str, Any]] = []

    def _visit(body: Iterable[ast.stmt], class_stack: tuple[str, ...]) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                qual = ".".join((*class_stack, node.name))
                out.append(
                    {
                        "name": node.name,
                        "qualname": qual,
                        "module": mod,
                        "kind": "class",
                        "signature": f"class {node.name}",
                        "docstring": (ast.get_docstring(node) or "")[:4000],
                        "source_ref": str(path),
                        "line": node.lineno,
                        "source_sha256": sha,
                    }
                )
                _visit(node.body, (*class_stack, node.name))
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                qual = ".".join((*class_stack, node.name))
                prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                try:
                    sig = f"{prefix} {node.name}({ast.unparse(node.args)})"
                except Exception:
                    sig = f"{prefix} {node.name}(...)"
                out.append(
                    {
                        "name": node.name,
                        "qualname": qual,
                        "module": mod,
                        "kind": "method" if class_stack else "function",
                        "signature": sig,
                        "docstring": (ast.get_docstring(node) or "")[:4000],
                        "source_ref": str(path),
                        "line": node.lineno,
                        "source_sha256": sha,
                    }
                )

    _visit(tree.body, ())
    return out


def _build_fts_cache(
    db_path: Path,
    *,
    fingerprint: str,
    files: Sequence[tuple[Path, Path]],
    version: Any,
    truncated: bool,
) -> bool:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix="sym-", suffix=".sqlite3.tmp", dir=db_path.parent
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
    except OSError:
        return False

    try:
        conn = sqlite3.connect(tmp_path)
        try:
            conn.execute("PRAGMA journal_mode=OFF")
            conn.execute("PRAGMA synchronous=OFF")
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute(
                """
                CREATE TABLE symbols (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    qualname TEXT NOT NULL,
                    module TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    signature TEXT NOT NULL,
                    docstring TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    line INTEGER NOT NULL,
                    source_sha256 TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE symbols_fts USING fts5(
                    name, qualname, module, signature, docstring,
                    content='symbols', content_rowid='id',
                    tokenize="unicode61 tokenchars '_'"
                )
                """
            )
            rows: list[tuple[Any, ...]] = []
            for root, path in files:
                for item in _extract_file_symbols(root, path):
                    rows.append(
                        (
                            item["name"],
                            item["qualname"],
                            item["module"],
                            item["kind"],
                            item["signature"],
                            item["docstring"],
                            item["source_ref"],
                            item["line"],
                            item["source_sha256"],
                        )
                    )
            conn.executemany(
                """
                INSERT INTO symbols(
                    name, qualname, module, kind, signature,
                    docstring, source_ref, line, source_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")
            conn.executemany(
                "INSERT INTO meta(key, value) VALUES (?, ?)",
                [
                    ("schema_version", str(SYMBOL_INDEX_SCHEMA_VERSION)),
                    ("fingerprint", fingerprint),
                    ("version", str(version or "")),
                    ("file_count", str(len(files))),
                    ("symbol_count", str(len(rows))),
                    ("truncated", "1" if truncated else "0"),
                ],
            )
            conn.commit()
        finally:
            conn.close()
        os.replace(tmp_path, db_path)
        return True
    except (sqlite3.Error, OSError):
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        return False


def _cache_matches(db_path: Path, fingerprint: str) -> tuple[bool, int, bool]:
    if not db_path.is_file():
        return False, 0, False
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        finally:
            conn.close()
    except sqlite3.Error:
        return False, 0, False
    if meta.get("fingerprint") != fingerprint:
        return False, 0, False
    return True, int(meta.get("file_count") or 0), meta.get("truncated") == "1"


def _query_fts_cache(
    db_path: Path, query: str, *, version: Any, limit: int
) -> list[dict[str, Any]]:
    raw_terms = [t for t in _TOKEN_RE.findall(query) if t]
    if not raw_terms:
        return []
    # Deduplicate preserving order
    terms = list(dict.fromkeys(raw_terms))[:12]
    needle = query.strip().casefold()

    def _fts_expr(joiner: str) -> str:
        return f" {joiner} ".join(f'"{t}"*' for t in terms)

    rows_by_id: dict[int, tuple[float, dict[str, Any]]] = {}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        queries = [_fts_expr("AND")]
        if len(terms) > 1:
            queries.append(_fts_expr("OR"))
        for fts_q in queries:
            if len(rows_by_id) >= limit:
                break
            sql = """
                SELECT s.id, s.name, s.qualname, s.module, s.kind, s.signature,
                       s.docstring, s.source_ref, s.line, s.source_sha256,
                       bm25(symbols_fts, 10.0, 8.0, 2.0, 3.0, 1.0) AS rank
                FROM symbols_fts
                JOIN symbols s ON s.id = symbols_fts.rowid
                WHERE symbols_fts MATCH ?
                ORDER BY rank
                LIMIT ?
            """
            try:
                fetched = conn.execute(sql, (fts_q, max(limit * 3, 20))).fetchall()
            except sqlite3.Error:
                continue
            for r in fetched:
                sid = int(r["id"])
                if sid in rows_by_id:
                    continue
                score = float(r["rank"])
                name_low = str(r["name"]).casefold()
                qual_low = str(r["qualname"]).casefold()
                if name_low == needle or qual_low == needle:
                    score -= 100.0
                elif needle in name_low or needle in qual_low:
                    score -= 25.0
                rows_by_id[sid] = (
                    score,
                    {
                        "name": r["name"],
                        "qualname": r["qualname"],
                        "module": r["module"],
                        "kind": r["kind"],
                        "signature": r["signature"],
                        "docstring": r["docstring"],
                        "source_ref": r["source_ref"],
                        "line": int(r["line"]),
                        "source_kind": "sdk_source",
                        "version": version,
                        "source_sha256": r["source_sha256"],
                        "runtime_verified": False,
                    },
                )
    finally:
        conn.close()

    ordered = sorted(rows_by_id.values(), key=lambda pair: pair[0])
    return [item for _, item in ordered[:limit]]


def _fallback_linear_search(
    files: Sequence[tuple[Path, Path]], query: str, *, version: Any, limit: int
) -> tuple[list[dict[str, Any]], int, bool]:
    terms = [t.casefold() for t in _TOKEN_RE.findall(query) if t]
    needle = query.strip().casefold()
    deadline = time.monotonic() + 5.0
    scored: list[tuple[int, dict[str, Any]]] = []
    scanned = 0
    truncated = False
    for root, path in files:
        if time.monotonic() >= deadline:
            truncated = True
            break
        scanned += 1
        for item in _extract_file_symbols(root, path):
            hay = " ".join(
                (item["name"], item["qualname"], item["signature"], item["docstring"])
            ).casefold()
            if needle in item["name"].casefold() or needle in item["qualname"].casefold():
                score = 100
            elif terms and all(t in hay for t in terms):
                score = 50
            elif terms and any(t in hay for t in terms):
                score = sum(10 for t in terms if t in hay)
            else:
                continue
            scored.append(
                (
                    -score,
                    {
                        **item,
                        "source_kind": "sdk_source",
                        "version": version,
                        "runtime_verified": False,
                    },
                )
            )
    scored.sort(key=lambda pair: pair[0])
    return [item for _, item in scored[:limit]], scanned, truncated


def ensure_symbol_index(
    roots: Iterable[str | Path],
    *,
    version: Any = None,
    cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Pre-warm or verify the version-locked SQLite FTS5 symbol cache for given SDK roots."""
    resolved_roots = [Path(v).resolve() for v in roots if Path(v).is_dir() or Path(v).is_file()]
    if not resolved_roots:
        return {"status": "source_missing", "indexed": False, "file_count": 0}
    files, truncated = _collect_source_files(resolved_roots)
    if not files:
        return {"status": "source_missing", "indexed": False, "file_count": 0}
    fp = _roots_fingerprint(resolved_roots, files, version)
    cdir = Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    db_path = cdir / f"sym-{fp[:16]}.sqlite3"
    ok, count, was_trunc = _cache_matches(db_path, fp)
    if ok:
        return {
            "status": "partial" if was_trunc else "ready",
            "indexed": True,
            "cache_hit": True,
            "file_count": count,
            "db_path": str(db_path),
        }
    built = _build_fts_cache(
        db_path, fingerprint=fp, files=files, version=version, truncated=truncated
    )
    return {
        "status": "partial" if truncated else ("ready" if built else "fallback"),
        "indexed": built,
        "cache_hit": False,
        "file_count": len(files),
        "db_path": str(db_path) if built else None,
    }


def describe_symbols(
    roots: Iterable[str | Path],
    query: str,
    *,
    version: Any = None,
    limit: int = 6,
    cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    if not query.strip() or not 1 <= limit <= 20:
        raise ValueError("A symbol query and a limit between 1 and 20 are required")
    resolved_roots = [Path(v).resolve() for v in roots if Path(v).is_dir() or Path(v).is_file()]
    if not resolved_roots:
        return {
            "status": "source_missing",
            "results": [],
            "scanned_files": 0,
            "execution_available": True,
        }
    files, truncated = _collect_source_files(resolved_roots)
    if not files:
        return {
            "status": "source_missing",
            "results": [],
            "scanned_files": 0,
            "execution_available": True,
        }

    fp = _roots_fingerprint(resolved_roots, files, version)
    cdir = Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    db_path = cdir / f"sym-{fp[:16]}.sqlite3"
    ok, cached_files, cached_trunc = _cache_matches(db_path, fp)
    if not ok:
        ok = _build_fts_cache(
            db_path, fingerprint=fp, files=files, version=version, truncated=truncated
        )
        cached_files = len(files)
        cached_trunc = truncated

    if ok:
        try:
            results = _query_fts_cache(db_path, query, version=version, limit=limit)
            return {
                "status": "partial" if cached_trunc else "ready",
                "results": results,
                "scanned_files": cached_files,
                "indexed": True,
                "execution_available": True,
            }
        except sqlite3.Error:
            pass

    results, scanned, lin_trunc = _fallback_linear_search(
        files, query, version=version, limit=limit
    )
    return {
        "status": "partial" if (truncated or lin_trunc) else "ready",
        "results": results,
        "scanned_files": scanned,
        "indexed": False,
        "execution_available": True,
    }
