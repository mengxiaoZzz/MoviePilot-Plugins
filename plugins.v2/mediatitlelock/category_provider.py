"""MoviePilot V2 / V3 媒体分类路径适配层。

按稳定性由高到低依次解析可用分类目录路径，并隔离宿主内部模块依赖：
1. V2 官方链接口：``MediaChain().media_category()``
2. V3 公开分类 SDK：``app.sdk.classification``（向前兼容未来开放的路径查询入口）
3. V3 宿主只读解析器：``app.application.classification.reference.classification_category_resolver_snapshot``
4. V3 运行时策略兜底：``app.application.chain.context.get_chain_runtime_context``
"""

import importlib
import sys
from dataclasses import dataclass
from typing import Any, Callable, Iterable, List, Optional


_SDK_PATH_GETTERS = ("category_paths", "list_category_paths")
SUPPORTED_MEDIA_TYPES = ("电影", "电视剧")
_EXCLUDED_SYSTEM_PATHS = frozenset({"未分类", "未分类/通用"})
_UNCATEGORIZED_ID_SUFFIX = ".uncategorized"


def _import_optional(module_name: str) -> Any:
    """安全导入可选宿主模块；模块不存在或被显式屏蔽时返回 None。"""

    if module_name in sys.modules:
        return sys.modules[module_name]
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class CategoryResolution:
    """一次分类目录路径查询结果及其来源接口。"""

    items: List[str]
    source: str


def _normalize_media_type(media_type: Any) -> str:
    return str(getattr(media_type, "value", media_type) or "").strip()


def _normalize_safe_path(raw_path: Any) -> str:
    """将路径段序列或斜杠路径规范化为安全相对路径；非法段返回空串。"""

    if raw_path is None:
        return ""
    if isinstance(raw_path, str):
        text = raw_path.strip()
        if not text:
            return ""
        segments = text.split("/")
    elif isinstance(raw_path, (list, tuple)):
        segments = [str(segment or "").strip() for segment in raw_path]
    else:
        return ""

    cleaned = []
    for segment in segments:
        if not segment or segment in (".", "..") or "/" in segment or "\\" in segment:
            return ""
        cleaned.append(segment)
    return "/".join(cleaned)


def _is_excluded_category_path(path: str) -> bool:
    return path in _EXCLUDED_SYSTEM_PATHS


def _is_excluded_policy_category(entry: Any) -> bool:
    category_id = str(getattr(entry, "id", "") or "").strip().casefold()
    return category_id.endswith(_UNCATEGORIZED_ID_SUFFIX)


def _dedupe_paths(raw_paths: Iterable[Any], *, exclude_system: bool = True) -> List[str]:
    result: List[str] = []
    seen = set()
    for raw_path in raw_paths:
        normalized = _normalize_safe_path(raw_path)
        if not normalized or normalized in seen:
            continue
        if exclude_system and _is_excluded_category_path(normalized):
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _query_supported_paths(getter: Callable[[Any], Any], media_type: Any) -> List[str]:
    """查询指定媒体类型，或仅聚合电影与电视剧的启用安全分类路径（排除音乐与系统未分类）。"""

    if media_type is not None:
        raw_paths = getter(media_type)
        if raw_paths is None:
            raise ValueError("MoviePilot 分类接口未返回有效分类路径")
        return _dedupe_paths(raw_paths)

    raw_all = getter(None)
    if raw_all is None:
        raise ValueError("MoviePilot 分类接口未返回有效分类路径")
    all_paths = _dedupe_paths(raw_all)
    allowed = set()
    for supported_type in SUPPORTED_MEDIA_TYPES:
        raw_typed = getter(supported_type)
        if raw_typed is not None:
            allowed.update(_dedupe_paths(raw_typed))
    return [path for path in all_paths if path in allowed]


class CategoryProvider:
    """隔离 MoviePilot V2/V3 分类读取差异并记录当前生效的接口来源。"""

    def __init__(self, media_chain_factory: Callable[[], Any]):
        self._media_chain_factory = media_chain_factory
        self._last_source = ""

    @property
    def last_source(self) -> str:
        return self._last_source

    def available_categories(self, media_type: Any = None) -> List[str]:
        """返回按当前宿主接口解析出的启用安全分类路径列表。"""

        try:
            resolution = self.resolve(media_type=media_type)
        except Exception:
            self._last_source = "unavailable"
            raise
        self._last_source = resolution.source
        return resolution.items

    def resolve(self, media_type: Any = None) -> CategoryResolution:
        """依次探测 V2 链接口、V3 公开 SDK、V3 只读解析器与运行时策略兜底。"""

        legacy = self._resolve_v2_media_chain(media_type)
        if legacy is not None:
            return legacy

        sdk_result = self._resolve_v3_sdk(media_type)
        if sdk_result is not None:
            return sdk_result

        resolver_result = self._resolve_v3_reference_resolver(media_type)
        if resolver_result is not None:
            return resolver_result

        policy_result = self._resolve_v3_runtime_policy(media_type)
        if policy_result is not None:
            return policy_result

        raise RuntimeError("MoviePilot 分类接口不可用，无法读取可用分类路径")

    def _resolve_v2_media_chain(self, media_type: Any) -> Optional[CategoryResolution]:
        chain = self._media_chain_factory()
        legacy_getter = getattr(chain, "media_category", None)
        if not callable(legacy_getter):
            return None
        category_config = legacy_getter()
        if not isinstance(category_config, dict):
            raise ValueError("MoviePilot 分类配置不可用")
        type_name = _normalize_media_type(media_type)
        categories: List[str] = []
        seen = set()
        for group_name, group_items in category_config.items():
            if type_name:
                if group_name != type_name:
                    continue
            elif group_name not in SUPPORTED_MEDIA_TYPES:
                continue
            if not isinstance(group_items, (list, tuple, set)):
                continue
            for item in group_items:
                category = str(item or "").strip()
                if category and not _is_excluded_category_path(category) and category not in seen:
                    seen.add(category)
                    categories.append(category)
        return CategoryResolution(items=categories, source="v2_media_chain")

    @staticmethod
    def _resolve_v3_sdk(media_type: Any) -> Optional[CategoryResolution]:
        classification_sdk = _import_optional("app.sdk.classification")
        if classification_sdk is None:
            return None

        getter = None
        for attr in _SDK_PATH_GETTERS:
            candidate = getattr(classification_sdk, attr, None)
            if callable(candidate):
                getter = candidate
                break
        if getter is None:
            return None

        return CategoryResolution(
            items=_query_supported_paths(getter, media_type),
            source="v3_sdk",
        )

    @staticmethod
    def _resolve_v3_reference_resolver(media_type: Any) -> Optional[CategoryResolution]:
        reference_module = _import_optional("app.application.classification.reference")
        if reference_module is None:
            return None
        snapshot_getter = getattr(reference_module, "classification_category_resolver_snapshot", None)
        if not callable(snapshot_getter):
            return None

        resolver = snapshot_getter()
        category_paths = getattr(resolver, "category_paths", None)
        if not callable(category_paths):
            return None
        return CategoryResolution(
            items=_query_supported_paths(category_paths, media_type),
            source="v3_resolver",
        )

    @staticmethod
    def _resolve_v3_runtime_policy(media_type: Any) -> Optional[CategoryResolution]:
        context_module = _import_optional("app.application.chain.context")
        if context_module is None:
            return None
        context_getter = getattr(context_module, "get_chain_runtime_context", None)
        if not callable(context_getter):
            return None

        runtime_ctx = context_getter()
        service = getattr(runtime_ctx, "classification_service", None)
        if service is None:
            return None

        policy = None
        for holder in (service, getattr(service, "runtime", None)):
            if holder is None:
                continue
            active_getter = getattr(holder, "active_policy", None)
            if callable(active_getter):
                policy = active_getter()
                break
            direct_policy = getattr(holder, "policy", None)
            if direct_policy is not None:
                policy = direct_policy
                break

        categories = getattr(policy, "categories", None)
        if not isinstance(categories, (list, tuple)):
            return None

        type_name = _normalize_media_type(media_type)
        raw_paths: List[Any] = []
        for entry in categories:
            if not getattr(entry, "enabled", True):
                continue
            if _is_excluded_policy_category(entry):
                continue
            entry_type = _normalize_media_type(getattr(entry, "media_type", None))
            if type_name:
                if entry_type != type_name:
                    continue
            elif entry_type not in SUPPORTED_MEDIA_TYPES:
                continue
            path = getattr(entry, "path", None)
            if path:
                raw_paths.append(path)
        return CategoryResolution(items=_dedupe_paths(raw_paths), source="v3_policy_fallback")
