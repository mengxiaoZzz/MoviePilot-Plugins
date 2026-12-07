import re
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator, List, Optional, Tuple


TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
MIGRATION_BACKUP_SUFFIX = ".before-source-id-v2.bak"
CATEGORY_MIGRATION_BACKUP_SUFFIX = ".before-category-v3.bak"
EMPTY_CATEGORY_FILTER = "__empty__"
_CHINESE_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002ceaf]")


def _has_chinese(text: Optional[str]) -> int:
    """判断文本是否包含中文汉字字符。"""

    return 1 if text and _CHINESE_CHAR_RE.search(str(text)) else 0


@dataclass(frozen=True)
class TitleBinding:
    """固定标题绑定记录。"""

    media_source: str
    media_id: str
    canonical_title: str
    canonical_year: str = ""
    media_category: str = ""
    # 仅保留该字段以兼容旧数据库；1.0.3 起不再读取或写入媒体根目录。
    media_root_name: str = ""
    origin: str = "automatic"
    server_name: str = ""
    server_item_id: str = ""
    media_path: str = ""
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict:
        """转换为接口和页面可使用的字典。"""

        return asdict(self)


@dataclass(frozen=True)
class BindingPage:
    items: List[TitleBinding]
    total: int
    page: int
    page_size: int
    page_count: int


class BindingStore:
    """使用插件私有 SQLite 文件保存标题绑定。"""

    def __init__(self, database_path: Path):
        self._database_path = Path(database_path)
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache = {}
        self._lock = threading.RLock()
        self._initialize()
        self.reload_cache()

    @staticmethod
    def _key(media_source: str, media_id: str) -> tuple:
        return media_source, media_id

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.create_function("has_chinese", 1, _has_chinese, deterministic=True)
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("PRAGMA journal_mode = WAL")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _create_table(connection: sqlite3.Connection, table_name: str = "title_bindings") -> None:
        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {table_name} (
                media_source TEXT NOT NULL,
                media_id TEXT NOT NULL,
                canonical_title TEXT NOT NULL,
                canonical_year TEXT NOT NULL DEFAULT '',
                media_category TEXT NOT NULL DEFAULT '',
                media_root_name TEXT NOT NULL DEFAULT '',
                origin TEXT NOT NULL,
                server_name TEXT NOT NULL DEFAULT '',
                server_item_id TEXT NOT NULL DEFAULT '',
                media_path TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (media_source, media_id)
            )
            """
        )

    def _initialize(self) -> None:
        with self._connect() as connection:
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(title_bindings)").fetchall()
            }
            if "media_type" in columns:
                self._backup_before_migration(connection)
                self._migrate_legacy_schema(connection)
            else:
                self._create_table(connection)
            self._ensure_category_column(connection)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_title_bindings_updated_at "
                "ON title_bindings(updated_at DESC)"
            )

    def _backup_before_migration(self, connection: sqlite3.Connection) -> None:
        self._backup_database(connection, MIGRATION_BACKUP_SUFFIX)

    def _backup_database(
        self, connection: sqlite3.Connection, suffix: str
    ) -> None:
        backup_path = Path(f"{self._database_path}{suffix}")
        if backup_path.exists():
            return
        backup_connection = sqlite3.connect(backup_path)
        try:
            connection.backup(backup_connection)
        finally:
            backup_connection.close()

    def _ensure_category_column(self, connection: sqlite3.Connection) -> None:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(title_bindings)").fetchall()
        }
        if "media_category" in columns:
            return
        self._backup_database(connection, CATEGORY_MIGRATION_BACKUP_SUFFIX)
        connection.execute(
            "ALTER TABLE title_bindings "
            "ADD COLUMN media_category TEXT NOT NULL DEFAULT ''"
        )

    def _migrate_legacy_schema(self, connection: sqlite3.Connection) -> None:
        rows = connection.execute(
            "SELECT * FROM title_bindings ORDER BY updated_at ASC, rowid ASC"
        ).fetchall()
        connection.execute("DROP TABLE IF EXISTS title_bindings_source_id")
        self._create_table(connection, "title_bindings_source_id")
        for row in rows:
            connection.execute(
                """
                INSERT OR REPLACE INTO title_bindings_source_id (
                    media_source, media_id, canonical_title, canonical_year,
                    media_category, media_root_name, origin, server_name,
                    server_item_id, media_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["media_source"],
                    row["media_id"],
                    row["canonical_title"],
                    row["canonical_year"],
                    row["media_category"] if "media_category" in row.keys() else "",
                    row["media_root_name"],
                    row["origin"],
                    row["server_name"],
                    row["server_item_id"],
                    row["media_path"],
                    row["created_at"],
                    row["updated_at"],
                ),
            )
        connection.execute("DROP TABLE title_bindings")
        connection.execute(
            "ALTER TABLE title_bindings_source_id RENAME TO title_bindings"
        )

    @staticmethod
    def _from_row(row: sqlite3.Row) -> TitleBinding:
        return TitleBinding(**dict(row))

    def reload_cache(self) -> None:
        """从数据库重新加载内存缓存。"""

        with self._lock, self._connect() as connection:
            rows = connection.execute("SELECT * FROM title_bindings").fetchall()
            self._cache = {
                self._key(row["media_source"], row["media_id"]): self._from_row(row)
                for row in rows
            }

    def get(self, media_source: str, media_id: str) -> Optional[TitleBinding]:
        """读取一条标题绑定。"""

        with self._lock:
            return self._cache.get(self._key(media_source, media_id))

    def insert_if_absent(self, binding: TitleBinding) -> bool:
        """仅在身份尚未绑定时写入，保证首次成功整理的标题优先。"""

        now = datetime.now().strftime(TIME_FORMAT)
        values = (
            binding.media_source,
            binding.media_id,
            binding.canonical_title,
            binding.canonical_year,
            binding.media_category,
            binding.media_root_name,
            binding.origin,
            binding.server_name,
            binding.server_item_id,
            binding.media_path,
            binding.created_at or now,
            now,
        )
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO title_bindings (
                    media_source, media_id, canonical_title, canonical_year,
                    media_category, media_root_name, origin, server_name,
                    server_item_id, media_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
            inserted = cursor.rowcount == 1
            if inserted:
                self._refresh_cached_binding(connection, binding.media_source, binding.media_id)
            return inserted

    def upsert(self, binding: TitleBinding) -> bool:
        """新增或覆盖一条人工标题绑定。"""

        now = datetime.now().strftime(TIME_FORMAT)
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO title_bindings (
                    media_source, media_id, canonical_title, canonical_year,
                    media_category, media_root_name, origin, server_name,
                    server_item_id, media_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(media_source, media_id) DO UPDATE SET
                    canonical_title = excluded.canonical_title,
                    canonical_year = excluded.canonical_year,
                    media_category = excluded.media_category,
                    media_root_name = excluded.media_root_name,
                    origin = excluded.origin,
                    server_name = excluded.server_name,
                    server_item_id = excluded.server_item_id,
                    media_path = excluded.media_path,
                    updated_at = excluded.updated_at
                """,
                (
                    binding.media_source,
                    binding.media_id,
                    binding.canonical_title,
                    binding.canonical_year,
                    binding.media_category,
                    binding.media_root_name,
                    binding.origin,
                    binding.server_name,
                    binding.server_item_id,
                    binding.media_path,
                    binding.created_at or now,
                    now,
                ),
            )
            if cursor.rowcount != 1:
                return False
            self._refresh_cached_binding(connection, binding.media_source, binding.media_id)
            return True

    def _refresh_cached_binding(
        self,
        connection: sqlite3.Connection,
        media_source: str,
        media_id: str,
    ) -> None:
        row = connection.execute(
            "SELECT * FROM title_bindings WHERE media_source = ? AND media_id = ?",
            (media_source, media_id),
        ).fetchone()
        self._cache[self._key(media_source, media_id)] = self._from_row(row)

    def delete(self, media_source: str, media_id: str) -> bool:
        """删除一条标题绑定并返回是否影响了数据库记录。"""

        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM title_bindings WHERE media_source = ? AND media_id = ?",
                (media_source, media_id),
            )
            deleted = cursor.rowcount == 1
            if deleted:
                self._cache.pop(self._key(media_source, media_id), None)
            return deleted

    @staticmethod
    def _filter_clause(
        tmdbid: str = "",
        title: str = "",
        category: str = "",
        origin: str = "",
        no_chinese: bool = False,
        no_year: bool = False,
    ) -> Tuple[str, List[str]]:
        conditions = []
        values = []
        tmdbid = str(tmdbid or "").strip()
        title = str(title or "").strip()
        category = str(category or "").strip()
        origin = str(origin or "").strip()
        if tmdbid:
            conditions.append(
                "(media_source = 'themoviedb' AND media_id LIKE ? ESCAPE '\\')"
            )
            values.append(
                f"%{tmdbid.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
            )
        if title:
            conditions.append("canonical_title LIKE ? ESCAPE '\\'")
            values.append(
                f"%{title.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
            )
        if category:
            if category == EMPTY_CATEGORY_FILTER:
                conditions.append("TRIM(COALESCE(media_category, '')) = ''")
            else:
                conditions.append("media_category = ?")
                values.append(category)
        if origin:
            conditions.append("origin = ?")
            values.append(origin)
        if no_chinese:
            conditions.append("has_chinese(canonical_title) = 0")
        if no_year:
            conditions.append("TRIM(COALESCE(canonical_year, '')) = ''")
        return (f" WHERE {' AND '.join(conditions)}" if conditions else ""), values

    def list_bindings(
        self,
        limit: int = 500,
        tmdbid: str = "",
        title: str = "",
        category: str = "",
        origin: str = "",
        no_chinese: bool = False,
        no_year: bool = False,
    ) -> List[TitleBinding]:
        """按更新时间倒序返回绑定记录。"""

        safe_limit = min(max(int(limit), 1), 5000)
        clause, values = self._filter_clause(
            tmdbid=tmdbid,
            title=title,
            category=category,
            origin=origin,
            no_chinese=no_chinese,
            no_year=no_year,
        )
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM title_bindings{clause} "
                "ORDER BY updated_at DESC LIMIT ?",
                (*values, safe_limit),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def count(
        self,
        tmdbid: str = "",
        title: str = "",
        category: str = "",
        origin: str = "",
        no_chinese: bool = False,
        no_year: bool = False,
    ) -> int:
        """返回绑定总数。"""

        clause, values = self._filter_clause(
            tmdbid=tmdbid,
            title=title,
            category=category,
            origin=origin,
            no_chinese=no_chinese,
            no_year=no_year,
        )
        with self._connect() as connection:
            row = connection.execute(
                f"SELECT COUNT(*) AS total FROM title_bindings{clause}", values
            ).fetchone()
        return int(row["total"])

    def paginate(
        self,
        page: int = 1,
        page_size: int = 25,
        tmdbid: str = "",
        title: str = "",
        category: str = "",
        origin: str = "",
        no_chinese: bool = False,
        no_year: bool = False,
    ) -> BindingPage:
        """在同一读事务中统计、纠正越界页码并查询，支持所有绑定。"""

        page_size = min(max(int(page_size), 1), 100)
        clause, values = self._filter_clause(
            tmdbid=tmdbid,
            title=title,
            category=category,
            origin=origin,
            no_chinese=no_chinese,
            no_year=no_year,
        )
        with self._connect() as connection:
            connection.execute("BEGIN")
            total = connection.execute(
                f"SELECT COUNT(*) FROM title_bindings{clause}", values
            ).fetchone()[0]
            page_count = max(1, (total + page_size - 1) // page_size)
            page = min(max(int(page), 1), page_count)
            rows = connection.execute(
                f"SELECT * FROM title_bindings{clause} "
                "ORDER BY updated_at DESC, rowid ASC LIMIT ? OFFSET ?",
                (*values, page_size, (page - 1) * page_size),
            ).fetchall()
        return BindingPage(
            items=[self._from_row(row) for row in rows], total=total,
            page=page, page_size=page_size, page_count=page_count,
        )

    def clear_cache(self) -> None:
        """释放插件停止后不再使用的内存缓存。"""

        with self._lock:
            self._cache.clear()
