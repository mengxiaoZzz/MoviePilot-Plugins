import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins.v2" / "mediatitlelock"))

from category_provider import CategoryProvider


class CategoryProviderTest(unittest.TestCase):
    def test_v2_media_chain_is_used_when_available(self):
        class LegacyChain:
            def media_category(self):
                return {"电影": ["华语电影", "华语电影"], "电视剧": ["国产剧", "日韩剧"]}

        provider = CategoryProvider(LegacyChain)
        self.assertEqual(provider.available_categories(), ["华语电影", "国产剧", "日韩剧"])
        self.assertEqual(provider.last_source, "v2_media_chain")
        self.assertEqual(provider.available_categories("电视剧"), ["国产剧", "日韩剧"])

    def test_v3_sdk_takes_priority_over_internal_reference_resolver(self):
        sdk_module = types.ModuleType("app.sdk.classification")
        sdk_module.category_paths = Mock(
            return_value=(("剧集", "日韩剧"), ("..", "越权"), "剧集/国产剧", ("剧集", "日韩剧"))
        )
        reference_module = types.ModuleType("app.application.classification.reference")
        reference_module.classification_category_resolver_snapshot = Mock(
            side_effect=AssertionError("命中公开 SDK 后不应再调用内部解析器")
        )

        provider = CategoryProvider(lambda: object())
        with patch.dict(sys.modules, {
            "app.sdk.classification": sdk_module,
            "app.application.classification.reference": reference_module,
        }):
            items = provider.available_categories("电视剧")

        self.assertEqual(items, ["剧集/日韩剧", "剧集/国产剧"])
        self.assertEqual(provider.last_source, "v3_sdk")
        sdk_module.category_paths.assert_called_once_with("电视剧")

    def test_v3_sdk_without_path_getter_falls_through_to_reference_resolver(self):
        sdk_module = types.ModuleType("app.sdk.classification")
        sdk_module.classify_media = lambda media: media
        reference_module = types.ModuleType("app.application.classification.reference")
        resolver = Mock()
        resolver.category_paths.return_value = (("剧集", "欧美剧集"), ("电影", "欧美电影"))
        reference_module.classification_category_resolver_snapshot = Mock(return_value=resolver)

        provider = CategoryProvider(lambda: object())
        with patch.dict(sys.modules, {
            "app.sdk.classification": sdk_module,
            "app.application.classification.reference": reference_module,
        }):
            items = provider.available_categories()

        self.assertEqual(items, ["剧集/欧美剧集", "电影/欧美电影"])
        self.assertEqual(provider.last_source, "v3_resolver")

    def test_v3_reference_runtime_error_propagates_and_marks_unavailable(self):
        reference_module = types.ModuleType("app.application.classification.reference")
        resolver = Mock()
        resolver.category_paths.side_effect = RuntimeError("分类策略服务异常")
        reference_module.classification_category_resolver_snapshot = Mock(return_value=resolver)

        provider = CategoryProvider(lambda: object())
        with patch.dict(sys.modules, {
            "app.sdk.classification": None,
            "app.application.classification.reference": reference_module,
        }):
            with self.assertRaises(RuntimeError):
                provider.available_categories()

        self.assertEqual(provider.last_source, "unavailable")

    def test_v3_runtime_policy_fallback_when_reference_module_is_missing(self):
        context_module = types.ModuleType("app.application.chain.context")
        policy = types.SimpleNamespace(categories=[
            types.SimpleNamespace(media_type="电视剧", name="显示名不采用", path=["剧集", "日韩剧"], enabled=True),
            types.SimpleNamespace(media_type="电视剧", name="已禁用", path=["剧集", "禁用"], enabled=False),
            types.SimpleNamespace(media_type="电视剧", name="非法路径", path=["..", "escape"], enabled=True),
            types.SimpleNamespace(media_type="电影", name="电影分类", path=["电影", "华语电影"], enabled=True),
        ])
        service = types.SimpleNamespace(active_policy=lambda: policy)
        context_module.get_chain_runtime_context = lambda: types.SimpleNamespace(classification_service=service)

        provider = CategoryProvider(lambda: object())
        with patch.dict(sys.modules, {
            "app.sdk.classification": None,
            "app.application.classification.reference": None,
            "app.application.chain.context": context_module,
        }):
            tv_items = provider.available_categories("电视剧")
            all_items = provider.available_categories()

        self.assertEqual(tv_items, ["剧集/日韩剧"])
        self.assertEqual(all_items, ["剧集/日韩剧", "电影/华语电影"])
        self.assertEqual(provider.last_source, "v3_policy_fallback")

    def test_music_and_uncategorized_fallbacks_are_excluded_across_providers(self):
        # 1. V3 只读解析器：过滤音乐分类（Album / Album/Compilation / EP / Single）与系统“未分类”，同时保持原有顺序
        reference_module = types.ModuleType("app.application.classification.reference")

        class FakeResolver:
            def category_paths(self, media_type=None):
                tv = (("剧集", "欧美剧集"), ("未分类",))
                movie = (("电影", "欧美电影"), ("未分类",))
                music = (("Album",), ("Album", "Compilation"), ("EP",), ("Single",), ("未分类",))
                if media_type == "电视剧":
                    return tv
                if media_type == "电影":
                    return movie
                if media_type == "音乐":
                    return music
                return tv + movie + music

        reference_module.classification_category_resolver_snapshot = lambda: FakeResolver()
        provider = CategoryProvider(lambda: object())
        with patch.dict(sys.modules, {
            "app.sdk.classification": None,
            "app.application.classification.reference": reference_module,
        }):
            self.assertEqual(provider.available_categories(), ["剧集/欧美剧集", "电影/欧美电影"])
            self.assertEqual(provider.available_categories("电视剧"), ["剧集/欧美剧集"])

        # 2. V3 运行时策略兜底：同样排除音乐类型和 *.uncategorized 系统分类
        context_module = types.ModuleType("app.application.chain.context")
        policy = types.SimpleNamespace(categories=[
            types.SimpleNamespace(id="tv.us", media_type="电视剧", name="欧美剧集", path=["剧集", "欧美剧集"], enabled=True),
            types.SimpleNamespace(id="tv.uncategorized", media_type="电视剧", name="未分类", path=["未分类"], enabled=True),
            types.SimpleNamespace(id="movie.uncategorized", media_type="电影", name="未分类", path=["未分类", "通用"], enabled=True),
            types.SimpleNamespace(id="music.album", media_type="音乐", name="Album", path=["Album"], enabled=True),
            types.SimpleNamespace(id="music.compilation", media_type="音乐", name="Album / Compilation", path=["Album", "Compilation"], enabled=True),
            types.SimpleNamespace(id="music.ep", media_type="音乐", name="EP", path=["EP"], enabled=True),
            types.SimpleNamespace(id="music.single", media_type="音乐", name="Single", path=["Single"], enabled=True),
        ])
        service = types.SimpleNamespace(active_policy=lambda: policy)
        context_module.get_chain_runtime_context = lambda: types.SimpleNamespace(classification_service=service)
        with patch.dict(sys.modules, {
            "app.sdk.classification": None,
            "app.application.classification.reference": None,
            "app.application.chain.context": context_module,
        }):
            self.assertEqual(provider.available_categories(), ["剧集/欧美剧集"])

        # 3. V2 MediaChain：同样排除音乐分组与“未分类”
        class LegacyWithMusic:
            def media_category(self):
                return {
                    "电影": ["华语电影", "未分类"],
                    "电视剧": ["国产剧"],
                    "音乐": ["Album", "EP", "Single"],
                }

        v2_provider = CategoryProvider(LegacyWithMusic)
        self.assertEqual(v2_provider.available_categories(), ["华语电影", "国产剧"])

    def test_missing_all_providers_raises_and_marks_unavailable(self):
        provider = CategoryProvider(lambda: object())
        with patch.dict(sys.modules, {
            "app.sdk.classification": None,
            "app.application.classification.reference": None,
            "app.application.chain.context": None,
        }):
            with self.assertRaises(RuntimeError):
                provider.available_categories()

        self.assertEqual(provider.last_source, "unavailable")


if __name__ == "__main__":
    unittest.main()
