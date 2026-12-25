"""打包前回归：把曾经反复出现的问题固化成断言。

只测纯逻辑，不启动 GUI，几秒钟跑完。任何一条失败都不允许打包。
"""
from __future__ import annotations

import os
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# 低内存机器上 OpenBLAS 会为每个线程预留大块缓冲，回归只需要单线程。
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

from app.services.ocr import Line, OcrResult  # noqa: E402
from app.services.overlay_policy import plan_overlays  # noqa: E402
from app.services.screen import DEFAULT_REGIONS  # noqa: E402
from app.services.session import GameSession  # noqa: E402


def check_overlay_policy() -> None:
    o = types.SimpleNamespace(champ_select=True, augments=True, shop=True, post_game=True)
    base = dict(
        connected=True, champion_id=1, bench=[], offer_ids=[], my_team=[], their_team=[],
        party=[], candidates=[], pending_pick=[], picked=[], stage=1, timer=20,
        shop_open=False, augment_visible=False,
    )

    def plan(phase: str, **kw):
        st = dict(base)
        st.update(kw)
        st["phase"] = phase
        return plan_overlays(st, o, shop_ready=kw.pop("shop_ready", True))

    assert plan("ChampSelect").champ and not plan("ChampSelect").shop
    assert not plan("Lobby", shop_open=True).shop
    assert not plan("InProgress", shop_open=True, candidates=[1, 2, 3]).shop
    assert plan("InProgress", shop_open=True, candidates=[1, 2, 3]).augments
    # 选完海克斯后 pending_pick 只用于确认，不应永久压住商店
    assert plan("InProgress", shop_open=True, pending_pick=[1, 2, 3]).shop
    assert not plan("EndOfGame", shop_open=True).shop
    assert plan("EndOfGame").post
    # augment_visible 只是“候选卡出现”的派生状态，不能单独挡住商店；
    # 真正挡商店的是 candidates（1.1.0 曾因滞后的 augment_visible 把商店永久压住）。
    assert plan("InProgress", shop_open=True, augment_visible=True).shop
    assert not plan("InProgress", shop_open=True, augment_visible=True, candidates=[1, 2, 3]).shop
    assert plan("InProgress", shop_open=True).shop
    # 1.1.4 回退：window_focused 不再阻断浮层（1.1.3 的严格焦点判断会导致完全无浮层）
    assert plan("ChampSelect", window_focused=False).champ
    assert plan("InProgress", shop_open=True, candidates=[1, 2, 3], window_focused=False).augments
    assert plan("InProgress", shop_open=True, window_focused=False).shop


def check_shop_text_detection() -> None:
    class St:
        shop_open = False
        ocr_text = ""
        ocr_ms = 0
        ocr_backend = ""
        ocr_seen = 0

    obj = types.SimpleNamespace(
        st=St(), _shop_seen=0, _emit=lambda *a: None,
        _augment_names=[], _name_to_id={}, _last_candidate_seen=0, _empty_hits=0,
        _augment_raw_frame=None,
        _update_candidates=lambda f: None, _note_empty_augment=lambda: None,
        _regions=dict(DEFAULT_REGIONS), _augment_positions={},
    )
    obj._augment_read = types.MethodType(GameSession._augment_read, obj)
    obj._augment_candidates = types.MethodType(GameSession._augment_candidates, obj)

    def feed(tag: str, text: str) -> bool:
        obj.st.shop_open = False
        obj._shop_seen = 0
        GameSession._on_ocr(obj, OcrResult(lines=[Line(text)], tag=tag))
        return bool(obj.st.shop_open)

    # 海克斯/装备提示里的词不能误判成商店
    assert not feed("augments", "推荐装备 购买 装备商店")
    assert not feed("shop", "推荐 装备 商店 搜索")
    # 商店专属页签才允许打开
    assert feed("shop", "所有物品")
    assert feed("shop", "配装方案")
    assert feed("shop", "可合成")
    assert feed("shop", "搜索物品")
    # 商店底部购买栏也能作为兜底信号，但不能只凭“推荐/装备/商店”就误开
    assert feed("shop", "购买装备 金币")
    assert not feed("shop", "推荐 装备 商店 搜索")
    # 部分版本商店自带「海克斯」页签：页签强特征优先，不能被“海克斯”二字关掉
    assert feed("shop", "所有物品 海克斯")
    assert not feed("shop", "海克斯 强化")


def check_shop_screen_regions() -> None:
    """关闭海克斯浮层时商店仍要识别；pending_pick 不能把商店 OCR 永久挡住。"""
    class St:
        candidates: list = []
        pending_pick = [1, 2, 3]
        shop_open = False

    o = types.SimpleNamespace(augments=False, shop=True, champ_select=False)
    obj = types.SimpleNamespace(st=St(), s=types.SimpleNamespace(overlay=o))
    assert GameSession._screen_regions(obj, "InProgress") == ["shop"]
    o.augments = True
    assert GameSession._screen_regions(obj, "InProgress") == ["augments", "shop"]
    St.candidates = [1, 2, 3]
    assert GameSession._screen_regions(obj, "InProgress") == ["augments"]
    St.candidates = []
    assert "shop" in GameSession._screen_regions(obj, "InProgress")
    # 商店已经打开时也要低频探测海克斯卡：旧逻辑完全不扫，卡出现时会整轮漏识别。
    # 误判由 _on_ocr 的“必须三张卡名逐字命中”强门槛兜住。
    St.shop_open = True
    assert GameSession._screen_regions(obj, "InProgress") == ["augments", "shop"]
    assert GameSession._screen_regions(obj, "EndOfGame") == []


def check_augment_does_not_flash() -> None:
    """单帧/两帧 OCR 漏读不能清空海克斯候选，否则浮层会反复 hide/show。"""
    class St:
        candidates = [1, 2, 3]
        pending_pick = []
        augment_visible = True
        picked = []
        stage = 1

    obj = types.SimpleNamespace(
        st=St(), _empty_hits=0, _empty_since=0.0,
        _last_candidate_seen=time.time(), _emit=lambda *a, **k: None,
        log=types.SimpleNamespace(emit=lambda *a: None),
        _last_pick_ts=0.0, _aug_hide_until=0.0,
    )
    for _ in range(10):
        GameSession._note_empty_augment(obj)
    assert obj.st.candidates == [1, 2, 3], "empty OCR frames must not hide the overlay"

    # 1.2 秒的暂时漏读也不能结束本轮（1.0.105 是 0.9 秒，动画/排队时容易误判）。
    obj._last_candidate_seen = time.time() - 1.2
    obj._last_lcu = time.time()
    obj._last_screen = time.time()
    obj.s = types.SimpleNamespace(perf=lambda: {"ocr_interval_ms": 1000, "tier": "balanced"})
    obj._poll_lcu = lambda: None
    obj._poll_screen = lambda: None
    GameSession._tick(obj)
    assert obj.st.candidates == [1, 2, 3], "1.2s must not end the round"

    # 只有超过 1.5 秒完全没有候选回包时，_tick 才允许确认本轮结束。
    obj._last_candidate_seen = time.time() - 1.6
    obj._last_lcu = time.time()
    obj._last_screen = time.time()
    GameSession._tick(obj)
    assert obj.st.candidates == [], "candidate TTL did not confirm selection"


def check_candidate_order_and_pick() -> None:
    """OCR 行序可能是乱的，候选必须按卡面从左到右；点击必须记录实际选中的海克斯。"""
    from app.services.ocr import Line
    from app.services.screen import DEFAULT_REGIONS

    class St:
        candidates = []
        pending_pick = []
        augment_visible = True
        picked = []
        stage = 1
        shop_open = False
        transformed = False
        ocr_text = ""
        ocr_ms = 0
        ocr_backend = ""
        ocr_seen = 0

    names = ["海克斯甲", "海克斯乙", "海克斯丙"]
    obj = types.SimpleNamespace(
        st=St(), _regions=DEFAULT_REGIONS, _augment_names=names,
        _name_to_id={n: i + 1 for i, n in enumerate(names)},
        _aug_hide_until=0.0, _last_candidate_seen=0.0,
        _empty_hits=0, _empty_since=0.0, _candidate_pos={}, _augment_positions={},
        _augment_raw_frame=None,
        _emit=lambda *a, **k: None, found=[],
        _update_candidates=lambda found, immediate=False: setattr(obj, "found", list(found)),
        _note_empty_augment=lambda: None,
    )
    obj._augment_read = types.MethodType(GameSession._augment_read, obj)
    obj._augment_candidates = types.MethodType(GameSession._augment_candidates, obj)
    # 故意打乱行序：右、左、中
    res = OcrResult(
        lines=[
            Line("海克斯丙", x=600, y=200, w=100, h=30),
            Line("海克斯甲", x=200, y=200, w=100, h=30),
            Line("海克斯乙", x=400, y=200, w=100, h=30),
        ],
        tag="augments", img_w=1000, img_h=500,
    )
    GameSession._on_ocr(obj, res)
    assert obj.found == [1, 2, 3], f"candidate order not left-to-right: {obj.found}"

    # 点击中间卡 → 记录 2，而不是一律记 0
    obj.st.candidates = [1, 2, 3]
    obj._candidate_pos = {1: (0.30, 0.47), 2: (0.50, 0.47), 3: (0.70, 0.47)}
    obj.ds = types.SimpleNamespace(aug=lambda aid: {"name": names[int(aid) - 1]})
    obj._last_pick_ts = 0.0
    obj._aug_hide_until = 0.0
    obj.card_at = lambda x, y: GameSession.card_at(obj, x, y)
    obj._is_pool_rewriter = lambda aid: GameSession._is_pool_rewriter(obj, aid)
    GameSession.mark_picked_external(obj, 0.50, 0.50)
    assert obj.st.picked == [2], f"picked wrong augment: {obj.st.picked}"
    assert obj.st.candidates == []


def check_honor_request() -> None:
    class Log:
        def emit(self, *a) -> None:
            pass

    class Client:
        def __init__(self) -> None:
            self.calls = []

        def honor_ballot(self):
            return {
                "eligibleAllies": [{"summonerId": 11, "summonerName": "A"}],
                "gameId": 987654,
                "votePool": {"votes": 1},
                "honoredPlayers": [],
            }

        def honor_player(self, sid, cat, gid):
            self.calls.append((int(sid), cat, int(gid)))
            return True, {}

    obj = types.SimpleNamespace(client=Client(), log=Log(), _honored=False)
    done, _msg = GameSession.honor_teammates(obj)
    assert done == 1
    assert obj.client.calls == [(11, "HEART", 987654)], obj.client.calls


def check_honor_retry_and_game_id() -> None:
    """ballot 的 gameId=0 时要从 gameflow 兜底；服务未就绪要重试一次而不是直接失败。"""
    from unittest.mock import patch

    from app.services.lcu import honor_error_text

    assert "点赞服务" in honor_error_text({"errorCode": "failed_to_contact_honor_server"})
    assert "已经点过" in honor_error_text({"errorCode": "already_voted"})

    class Log:
        def emit(self, *a) -> None:
            pass

    class Client:
        def __init__(self) -> None:
            self.calls = []
            self.fail_first = True

        def honor_ballot(self):
            return {
                "eligibleAllies": [{"summonerId": 22, "summonerName": "B"}],
                "gameId": 0,
                "votePool": {"votes": 1},
                "honoredPlayers": [],
            }

        def gameflow_session(self):
            return {"gameData": {"gameId": 301095689078}}

        def honor_player(self, sid, cat, gid):
            self.calls.append((int(sid), cat, int(gid)))
            if self.fail_first:
                self.fail_first = False
                return False, "failed_to_contact_honor_server"
            return True, {}

    obj = types.SimpleNamespace(client=Client(), log=Log(), _honored=False, _honor_game_id=0)
    obj._resolve_game_id = lambda: GameSession._resolve_game_id(obj)
    obj._honor_transient = GameSession._honor_transient
    with patch("app.services.session.time.sleep", lambda _s: None):
        done, msg = GameSession.honor_teammates(obj, wait=0.2)
    assert done == 1, msg
    assert obj.client.calls == [
        (22, "HEART", 301095689078),
        (22, "HEART", 301095689078),
    ], obj.client.calls


def check_honor_without_vote_pool() -> None:
    """部分客户端 ballot 不带 votePool，不能把它当成 0 票而自动跳过点赞。"""
    class Log:
        def emit(self, *a) -> None:
            pass

    class Client:
        def __init__(self) -> None:
            self.calls = []
            self.honored = []

        def honor_ballot(self):
            return {
                "eligibleAllies": [{"summonerId": 33, "summonerName": "C"}],
                "gameId": 0,
                "honoredPlayers": [{"summonerId": x} for x in self.honored],
            }

        def honor_player(self, sid, cat, gid):
            self.calls.append((int(sid), cat, int(gid)))
            self.honored.append(int(sid))
            return True, {}

        def gameflow_session(self):
            return {"gameData": {}}

        def eog_stats(self):
            return {}

    obj = types.SimpleNamespace(client=Client(), log=Log(), _honored=False,
                                _honor_game_id=0, _honor_gid_next=0.0)
    obj._resolve_game_id = lambda: GameSession._resolve_game_id(obj)
    obj._honor_transient = GameSession._honor_transient
    done, msg = GameSession.honor_teammates(obj, max_votes=1)
    assert done == 1, msg
    assert obj.client.calls == [(33, "HEART", 0)], obj.client.calls


def check_augment_ignores_description_row() -> None:
    """标题下方描述里的短词不能变成第 4 个候选。"""
    from app.services.screen import DEFAULT_REGIONS

    names = ["海克斯甲", "海克斯乙", "海克斯丙", "不动如山"]
    obj = types.SimpleNamespace(
        _regions=dict(DEFAULT_REGIONS),
        _augment_names=names,
        _name_to_id={n: i + 1 for i, n in enumerate(names)},
        _augment_positions={},
    )
    obj._augment_candidates = types.MethodType(GameSession._augment_candidates, obj)
    reg = DEFAULT_REGIONS["augments"]
    W, H = 1000, 400

    def line(text, nx, ny):
        cx = (nx - reg.x) / reg.w * W
        cy = (ny - reg.y) / reg.h * H
        return Line(text, conf=0.96, x=int(cx - 20), y=int(cy - 8), w=40, h=16)

    res = OcrResult(
        lines=[
            # 真标题行
            line("海克斯甲", 0.28, 0.36),
            line("海克斯乙", 0.50, 0.36),
            line("海克斯丙", 0.72, 0.36),
            # 描述行：即使撞上了真实海克斯名，也不能混进候选
            line("不动如山", 0.50, 0.47),
            line("不动如山", 0.72, 0.47),
        ],
        tag="augments", img_w=W, img_h=H,
    )
    found = obj._augment_candidates(res)
    assert found == [1, 2, 3], found


def check_augment_wide_line_filter() -> None:
    """描述行整行很宽，不能因为包含一个海克斯名就混进候选。"""
    from app.services.screen import DEFAULT_REGIONS

    names = ["海克斯甲", "海克斯乙", "海克斯丙", "不动如山"]
    obj = types.SimpleNamespace(
        _regions=dict(DEFAULT_REGIONS),
        _augment_names=names,
        _name_to_id={n: i + 1 for i, n in enumerate(names)},
        _augment_positions={}, _augment_confident=False,
    )
    obj._augment_candidates = types.MethodType(GameSession._augment_candidates, obj)
    reg = DEFAULT_REGIONS["augments"]
    W, H = 1000, 400

    def line(text, nx, ny, width):
        cx = (nx - reg.x) / reg.w * W
        cy = (ny - reg.y) / reg.h * H
        return Line(text, conf=0.96, x=int(cx - width / 2), y=int(cy - 8), w=width, h=16)

    res = OcrResult(
        lines=[
            line("海克斯甲", 0.28, 0.36, 40),
            line("海克斯乙", 0.50, 0.36, 40),
            line("海克斯丙", 0.72, 0.36, 40),
            # 与标题同一排、但横跨半张卡的描述行（w/img_w=0.4），必须被宽度过滤。
            # 位置故意放在两张标题之间：如果没被过滤，会变成第 4 个候选。
            line("不动如山", 0.60, 0.36, 400),
        ],
        tag="augments", img_w=W, img_h=H,
    )
    found = obj._augment_candidates(res)
    assert found == [1, 2, 3], f"wide description leaked into candidates: {found}"


def check_augment_two_cards_publish() -> None:
    """只读到 2 张时也要发布，避免整块浮层不出现；缺的卡位由 UI 提示未识别。"""
    from app.services.screen import DEFAULT_REGIONS

    names = ["海克斯甲", "海克斯乙", "海克斯丙"]
    obj = types.SimpleNamespace(
        _regions=dict(DEFAULT_REGIONS),
        _augment_names=names,
        _name_to_id={n: i + 1 for i, n in enumerate(names)},
        _augment_positions={}, _augment_confident=False,
    )
    obj._augment_candidates = types.MethodType(GameSession._augment_candidates, obj)
    reg = DEFAULT_REGIONS["augments"]
    W, H = 1000, 400

    def line(text, nx, ny):
        cx = (nx - reg.x) / reg.w * W
        cy = (ny - reg.y) / reg.h * H
        return Line(text, conf=0.96, x=int(cx - 20), y=int(cy - 8), w=40, h=16)

    res = OcrResult(
        lines=[line("海克斯甲", 0.28, 0.36), line("海克斯乙", 0.50, 0.36)],
        tag="augments", img_w=W, img_h=H,
    )
    found = obj._augment_candidates(res)
    assert found == [1, 2], f"two-card row should publish: {found}"


def check_augment_slots_ok() -> None:
    """3/4 张卡落在标准列位时，商店开着也可以单帧发布；偏太多则必须两帧。"""
    ok = GameSession._augment_slots_ok
    assert ok({1: (0.30, 0.37), 2: (0.50, 0.37), 3: (0.70, 0.37)})
    assert not ok({1: (0.15, 0.37), 2: (0.50, 0.37), 3: (0.85, 0.37)})
    assert not ok({1: (0.30, 0.37), 2: (0.50, 0.37)})
    # 4 选 1 时中心约 0.21/0.40/0.60/0.79；实测截图 (0.24/0.42/0.60/0.78) 应判为标准列位
    assert ok({1: (0.24, 0.37), 2: (0.42, 0.37), 3: (0.60, 0.37), 4: (0.78, 0.37)})
    assert ok({1: (0.21, 0.37), 2: (0.40, 0.37), 3: (0.60, 0.37), 4: (0.79, 0.37)})
    assert not ok({1: (0.10, 0.37), 2: (0.30, 0.37), 3: (0.55, 0.37), 4: (0.85, 0.37)})
    # 4 卡布局只读到 3 张时应触发增强图兜底
    pf = GameSession._augment_partial_four
    assert pf({1: (0.21, 0.37), 2: (0.40, 0.37), 3: (0.60, 0.37)})
    assert pf({1: (0.40, 0.37), 2: (0.60, 0.37), 3: (0.79, 0.37)})
    assert not pf({1: (0.30, 0.37), 2: (0.50, 0.37), 3: (0.70, 0.37)})


def check_screen_downscale() -> None:
    """没有 cv2 时截图缩放必须真的生效（旧实现对 0.7/0.9 是空操作）。"""
    import numpy as np

    from app.services.screen import ScreenCapture

    arr = np.zeros((100, 120, 3), dtype=np.uint8)
    out = ScreenCapture._downscale(arr, 0.7)
    assert out.shape == (70, 84, 3), out.shape
    assert ScreenCapture._downscale(arr, 1.0).shape == arr.shape


def check_lite_mode_threshold() -> None:
    """≤12 线程自动走低配识别间隔；显式选低配时任何机器都降负载。"""
    assert GameSession._is_lite("balanced", 4)
    assert GameSession._is_lite("balanced", 8)
    assert GameSession._is_lite("balanced", 12)
    assert not GameSession._is_lite("balanced", 16)
    assert GameSession._is_lite("low", 32)


def check_augment_rarity_suffix() -> None:
    """卡名和稀有度标签被 OCR 并成一行时，仍要能认出真实海克斯名。"""
    from app.services.screen import DEFAULT_REGIONS

    names = ["海克斯甲", "海克斯乙", "海克斯丙"]
    obj = types.SimpleNamespace(
        _regions=dict(DEFAULT_REGIONS),
        _augment_names=names,
        _name_to_id={n: i + 1 for i, n in enumerate(names)},
        _augment_positions={}, _augment_confident=False,
    )
    obj._augment_candidates = types.MethodType(GameSession._augment_candidates, obj)
    reg = DEFAULT_REGIONS["augments"]
    W, H = 1000, 400

    def line(text, nx, ny):
        cx = (nx - reg.x) / reg.w * W
        cy = (ny - reg.y) / reg.h * H
        return Line(text, conf=0.96, x=int(cx - 20), y=int(cy - 8), w=40, h=16)

    res = OcrResult(
        lines=[
            line("海克斯甲黄金", 0.28, 0.36),
            line("海克斯乙", 0.50, 0.36),
            line("海克斯丙棱彩", 0.72, 0.36),
        ],
        tag="augments", img_w=W, img_h=H,
    )
    found = obj._augment_candidates(res)
    assert found == [1, 2, 3], found


def check_bench_accepts_int_list() -> None:
    """部分客户端 benchChampions 直接给 championId 数组，不能因此整段解析失败。"""
    from app.services.lcu import parse_champ_select

    parsed = parse_champ_select({
        "localPlayerCellId": 0,
        "myTeam": [{"cellId": 0, "summonerId": 1}],
        "theirTeam": [],
        "benchChampions": [163, 27],
        "actions": [],
    })
    assert parsed["bench"] == [163, 27], parsed["bench"]


def check_champ_offer_title_ratio() -> None:
    """选人卡名按称号匹配，单字英雄名不能把“灰烬驱魔人”认成“烬”。"""
    from app.services.dataset import get_dataset

    ds = get_dataset()
    titles = {}
    names = {}
    for c in ds.champions:
        title = (c.get("title") or "").replace(" ", "")
        name = (c.get("name") or "").replace(" ", "")
        if title:
            titles[title] = int(c["id"])
        if name:
            names[name] = int(c["id"])

    obj = types.SimpleNamespace(_title_map=titles, _name_map=names)
    obj._match_champ_text = types.MethodType(GameSession._match_champ_text, obj)

    locke = next(int(c["id"]) for c in ds.champions if c["name"] == "洛克")
    urgot = next(int(c["id"]) for c in ds.champions if c["name"] == "厄加特")
    jarvan = next(int(c["id"]) for c in ds.champions if c["name"] == "嘉文四世")
    lee = next(int(c["id"]) for c in ds.champions if c["name"] == "李青")

    assert obj._match_champ_text("灰烬驱麻人") == locke
    assert obj._match_champ_text("无畏战车") == urgot
    assert obj._match_champ_text("德玛西亚子") == jarvan
    assert obj._match_champ_text("烬") == 0, "single-char 烬 must not match a long title"
    assert obj._match_champ_text("李青") == lee


def check_offer_slot_hysteresis() -> None:
    """单帧漏读/换字不能立刻把选人卡从 3 张掉到 2 张。"""
    obj = types.SimpleNamespace(
        _offer_slots={}, _offer_empty={}, _offer_slot_ts={},
        _offer_slot_pending={}, _offer_slot_hits={},
        _offer_pending=[], _offer_stable_hits=0,
        st=types.SimpleNamespace(offer_ids=[]), _emit=lambda *a, **k: None,
    )
    obj._apply_offer_slot = types.MethodType(GameSession._apply_offer_slot, obj)
    obj._publish_offer_slots = types.MethodType(GameSession._publish_offer_slots, obj)

    obj._apply_offer_slot("champ_offer_0", [1])
    assert obj._offer_slots["champ_offer_0"] == [1]
    obj._apply_offer_slot("champ_offer_0", [])
    assert obj._offer_slots["champ_offer_0"] == [1], "single empty frame must keep the card"
    obj._apply_offer_slot("champ_offer_0", [2])
    assert obj._offer_slots["champ_offer_0"] == [1], "new id needs two frames"
    obj._apply_offer_slot("champ_offer_0", [2])
    assert obj._offer_slots["champ_offer_0"] == [2]
    obj._offer_slot_ts["champ_offer_0"] = time.time() - 2.0
    obj._apply_offer_slot("champ_offer_0", [])
    assert obj._offer_slots["champ_offer_0"] == [], "stale slot should clear after 1.5s"

    # 首次结果立即发布，后续变化才走两帧防抖
    obj._offer_slots = {"champ_offer_0": [1]}
    obj._publish_offer_slots()
    assert obj.st.offer_ids == [1], obj.st.offer_ids


def check_counter_items() -> None:
    """针对敌方阵容的重伤/护甲/破盾要按英雄定位给出，且坦克不出巨蛇之牙。"""
    from app.services.counter_items import (
        ITEM_MORELLO,
        ITEM_MORTAL_REMINDER,
        ITEM_RANDUIN,
        ITEM_SERPENT,
        ITEM_SHADOWFLAME,
        ITEM_THORNMAIL,
        counter_items,
    )
    from app.services.dataset import get_dataset

    ds = get_dataset()
    by_name = {c["name"]: c for c in ds.champions}
    ashe = by_name["艾希"]
    annie = by_name["安妮"]
    ornn = by_name["奥恩"]

    def ids(items):
        return {int(x["id"]) for x in items}

    healers = [50, 16, 223]      # 斯维因 / 索拉卡 / 塔姆
    shields = [157, 43, 147]     # 亚索 / 卡尔玛 / 萨勒芬妮
    full_ad = [157, 238, 86, 122, 119]

    items, _ = counter_items(ds, ashe, healers, [])
    assert ITEM_MORTAL_REMINDER in ids(items), items
    items, _ = counter_items(ds, annie, healers, [])
    assert ITEM_MORELLO in ids(items), items
    items, _ = counter_items(ds, ornn, healers, [])
    assert ITEM_THORNMAIL in ids(items), items

    items, _ = counter_items(ds, ashe, shields, [])
    assert ITEM_SERPENT in ids(items), items
    items, _ = counter_items(ds, annie, shields, [])
    assert ITEM_SHADOWFLAME in ids(items), items
    items, _ = counter_items(ds, annie, shields, [1206])  # 魔法转物理
    assert ITEM_SERPENT in ids(items), items
    items, _ = counter_items(ds, ornn, shields, [])
    assert ITEM_SERPENT not in ids(items), items

    items, _ = counter_items(ds, ornn, full_ad, [])
    assert ITEM_RANDUIN in ids(items), items


def check_premade_inference() -> None:
    from app.services.premade import infer_premade_groups

    histories = {
        1: {"a", "b", "c"},
        2: {"a", "b"},
        3: {"a", "b"},
        4: {"c"},
        5: {"d", "e"},
        6: {"d", "e"},
    }
    groups = infer_premade_groups(histories, exclude={1})
    assert [2, 3] in groups, groups
    assert [5, 6] in groups, groups
    assert not infer_premade_groups({1: {"a"}, 2: {"a"}}), "one shared game is not enough"


def check_short_augment_ocr() -> None:
    """豪猪/电涌力场这类短名在 4K/低置信度下也要能命中。"""
    import types as _types

    from app.services.dataset import get_dataset
    from app.services.ocr import Line, OcrResult, compact, compact
    from app.services.screen import DEFAULT_REGIONS
    from app.services.session import GameSession

    ds = get_dataset()
    by_name = {a["name"]: int(a["id"]) for a in ds.augments}
    names = list(by_name)
    compact_names = {compact(n): n for n in names}
    compact_names.update({"电力涌场": "电涌力场", "电涌立场": "电涌力场", "豪诸": "豪猪"})
    obj = _types.SimpleNamespace(
        _regions={"augments": DEFAULT_REGIONS["augments"]},
        _augment_names=names,
        _compact_name=compact_names,
        _name_to_id=by_name,
    )
    obj._augment_read = _types.MethodType(GameSession._augment_read, obj)

    def read(text: str, width: int, conf: float):  # noqa: ANN001
        # 真实卡面一次至少 2~3 张；补两张同排的已知海克斯，验证短名不会被整行几何过滤掉。
        res = OcrResult(
            lines=[
                Line(text=text, conf=conf, x=700, y=100, w=width, h=22),
                Line(text="风语者的祝福", conf=0.6, x=1400, y=100, w=30, h=22),
                Line(text="亮出你的剑", conf=0.6, x=2100, y=100, w=30, h=22),
            ],
            img_w=3200, img_h=1800,
        )
        ids, _, _ = obj._augment_read(res)
        return ids

    # 两字名，4K 下标题宽度只有 ~1%，旧下限 1.2% 会直接漏掉
    assert by_name["豪猪"] in read("豪猪", 30, 0.35)
    # 其余两张都漏读时，精确短名也要能单独出候选
    single = OcrResult(
        lines=[Line(text="豪猪", conf=0.35, x=700, y=100, w=30, h=22)],
        img_w=3200, img_h=1800,
    )
    ids, _, _ = obj._augment_read(single)
    assert by_name["豪猪"] in ids
    # 别名要能落到官方的「电涌力场」
    assert by_name["电涌力场"] in read("电力涌场", 60, 0.5)
    assert by_name["豪猪"] in read("豪诸", 30, 0.4)


def check_prepare_champ_select() -> None:
    """1.4.0 合并面板：选人候选/推荐/备战席规则与独立选人浮层一致。"""
    from app.services.dataset import get_dataset
    from app.ui.overlay.champselect import prepare_champ_select

    ds = get_dataset()
    by_tier = {}
    for c in ds.champions:
        by_tier.setdefault(str(c.get("tier") or "")[:1].upper(), c)
    ids = [by_tier[t]["id"] for t in ("S", "A", "B", "C", "D") if t in by_tier]
    my_id = ids[1]  # A 档
    st = {"champion_id": my_id, "bench": ids, "offer_ids": [], "pick_locked": False}
    my, bench, rec, is_bench = prepare_champ_select(ds, st)
    assert my and int(my["id"]) == my_id
    assert all(int(c["id"]) != my_id for c in bench), "当前英雄不应重复出现在候选"
    assert rec and str(rec.get("tier"))[:1].upper() == "S", rec
    assert is_bench is False, "未锁定时点击候选是选英雄，不是备战席换人"
    _, _, _, is_bench2 = prepare_champ_select(ds, dict(st, pick_locked=True))
    assert is_bench2 is True
    # 未选英雄：客户端候选 2~3 个时保留，5 个（备战席）全列
    st0 = {"champion_id": 0, "bench": ids[:3], "offer_ids": [], "pick_locked": False}
    my0, bench0, rec0, is_bench0 = prepare_champ_select(ds, st0)
    assert my0 is None and len(bench0) == 3 and rec0 and is_bench0 is False
    st5 = {"champion_id": 0, "bench": ids, "offer_ids": [], "pick_locked": False}
    _, bench5, _, _ = prepare_champ_select(ds, st5)
    assert len(bench5) == 5, [c["name"] for c in bench5]
    # offer_ids 优先于 bench 作为卡面候选
    st_offer = {"champion_id": 0, "bench": [ids[4]], "offer_ids": [ids[0], ids[1]], "pick_locked": False}
    _, bench_offer, rec_offer, _ = prepare_champ_select(ds, st_offer)
    assert {int(c["id"]) for c in bench_offer} == {ids[0], ids[1]}, [c["name"] for c in bench_offer]
    assert rec_offer and int(rec_offer["id"]) == ids[0]


def check_wegame_launch_flow() -> None:
    """启动方式：auto/纯客户端默认纯净版；WeGame 模式没开先启动 WeGame，
    已运行则用 WeGameLauncher 让 WeGame 拉起游戏，绝不回退纯净客户端。"""
    import tempfile
    from pathlib import Path
    from app.services import launcher

    names = ("launch", "find_wegame", "find_wegame_launcher", "find_lol_client", "_process_running", "_wait_process")
    orig = {k: getattr(launcher, k) for k in names}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        pure = str(root / "英雄联盟" / "Launcher" / "Client.exe")
        saved_pure = str(root / "old" / "LeagueClient.exe")
        wg = str(root / "WEGAME" / "wegame.exe")
        wgl = str(root / "英雄联盟" / "WeGameLauncher" / "launcher.exe")
        for f in (pure, saved_pure, wg, wgl):
            Path(f).parent.mkdir(parents=True, exist_ok=True)
            Path(f).write_text("x", encoding="utf-8")
        launches = []
        running = [False]

        def fake_launch(path, args=None):
            launches.append((path, list(args or [])))
            return True, "已启动"

        launcher.launch = fake_launch
        launcher.find_lol_client = lambda: pure
        launcher.find_wegame = lambda: wg
        launcher.find_wegame_launcher = lambda: wgl
        launcher._process_running = lambda _names: running[0]
        launcher._wait_process = lambda _names, timeout=8.0: True
        try:
            # auto：即使上次保存的是 WeGame 路径，也默认启动纯净客户端
            launches.clear()
            ok, _msg, path = launcher.launch_smart("auto", wg)
            assert ok and path == pure and [p for p, _ in launches] == [pure], launches
            # auto：沿用已保存的纯净客户端路径
            launches.clear()
            ok, _msg, path = launcher.launch_smart("auto", saved_pure)
            assert ok and path == saved_pure and [p for p, _ in launches] == [saved_pure], launches
            # client：跳过保存的 WeGame 路径，直接纯净客户端
            launches.clear()
            ok, _msg, path = launcher.launch_smart("client", wg)
            assert ok and path == pure and [p for p, _ in launches] == [pure], launches
            # wegame + WeGame 已运行：只调用 WeGameLauncher，让它通知 WeGame 拉起游戏
            running[0] = True
            launches.clear()
            ok, _msg, path = launcher.launch_smart("wegame", saved_pure)
            assert ok and path == wgl and [p for p, _ in launches] == [wgl], launches
            # wegame + WeGame 未运行：先启动 WeGame(/StartFor=26)，再调用 WeGameLauncher
            running[0] = False
            launches.clear()
            ok, _msg, path = launcher.launch_smart("wegame", pure)
            assert ok and path == wgl and [p for p, _ in launches] == [wg, wgl], launches
            assert launches[0][1] == ["/StartFor=26"], launches
            # 找不到 WeGameLauncher 时：只打开 WeGame 的 LOL 页，仍然不回退纯净客户端
            running[0] = True
            launcher.find_wegame_launcher = lambda: ""
            launches.clear()
            ok, _msg, path = launcher.launch_smart("wegame", pure)
            assert ok and path == wg and [p for p, _ in launches] == [wg], launches
            # WeGame 与 WeGameLauncher 都没有：明确失败，不启动纯净客户端
            launcher.find_wegame = lambda: ""
            launches.clear()
            ok, _msg, path = launcher.launch_smart("wegame", pure)
            assert not ok and not launches and path == "", (ok, launches, path)
        finally:
            for k, v in orig.items():
                setattr(launcher, k, v)
    # 真实环境路径探测（本机有 WeGame/LOL 时）
    assert launcher.lol_root_for(r"D:\WeGameApps\英雄联盟\WeGameLauncher\launcher.exe").lower().endswith("英雄联盟")


def check_manual_honor_and_auto_return() -> None:
    """手动“点赞队友”必须取消自动返回房间，避免点完赞被自动切走。"""
    import threading
    from app.services.session import GameSession

    class Client:
        def __init__(self):
            self.calls = 0

        def play_again(self):
            self.calls += 1
            return True, {}

    class Log:
        def emit(self, *a, **k):
            pass

    c = Client()
    obj = types.SimpleNamespace(
        client=c, _played_again=False, _auto_play_again_cancelled=True,
        st=types.SimpleNamespace(phase="EndOfGame"), log=Log(), toast=Log(),
    )
    GameSession._play_again(obj)
    assert c.calls == 0, "手动点赞后自动返回必须被取消"
    obj._auto_play_again_cancelled = False
    GameSession._play_again(obj)
    assert c.calls == 1, "未取消时自动返回仍应可用"

    flags = types.SimpleNamespace(_manual_honor=False, _auto_play_again_cancelled=False, _honor_try_at=0.0)
    GameSession.begin_manual_honor(flags)
    assert flags._manual_honor and flags._auto_play_again_cancelled

    # 带锁的 honor_teammates 包装器仍能正常工作（手动线程与自动线程共用）
    class BallotClient:
        def honor_ballot(self):
            return {"gameId": 123, "eligibleAllies": [{"summonerId": 11, "summonerName": "A"}],
                    "honoredPlayers": [], "honorCategory": "HEART", "votePool": {"votes": 1}}

        def honor_player(self, sid, cat, gid):
            return True, "success"

    locked = types.SimpleNamespace(
        client=BallotClient(), log=Log(), _honored=False, _honor_game_id=0, _honor_gid_next=0.0,
        _honor_lock=threading.Lock(),
    )
    locked._honor_transient = GameSession._honor_transient
    done, msg = GameSession.honor_teammates(locked, max_votes=1)
    assert done == 1 and locked._honored, (done, msg)


def check_brand_no_old_subtitle() -> None:
    """1.5.2：左上角品牌块去掉旧副标题，只保留 HexVect + ASSIST 版本行。"""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    txt = (root / "app" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "最終的な兵器AL" not in txt, "旧副标题应已删除"
    assert 'Label("HexVect", 17' in txt, "产品名字号应放大"
    assert "ASSIST · v{paths.VERSION}" in txt, "版本行应保留"
    assert 'Label(f"ASSIST · v{paths.VERSION}", 9' in txt, "版本行字号应放大"


def check_no_video_easter_egg() -> None:
    """1.5.1：彩蛋视频（随包 easter.mp4 / QtMultimedia 播放窗）必须已删除。"""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    assert not (root / "app" / "ui" / "easter_video.py").exists()
    assert not (root / "app" / "assets" / "easter.mp4").exists()
    for rel in ("app/ui/main_window.py", "app/ui/easter.py"):
        txt = (root / rel).read_text(encoding="utf-8")
        assert "easter_video" not in txt and "easter.mp4" not in txt, rel
        assert "QtMultimedia" not in txt and "QMediaPlayer" not in txt, rel
    assert "logo_clicked" not in (root / "app" / "ui" / "easter.py").read_text(encoding="utf-8")


def check_dock_layout() -> None:
    """外侧停靠：窗口化贴游戏边缘且不覆盖游戏；全屏/无留白转边缘折叠模式。"""
    from app.services import dock

    mon = (0, 0, 1920, 1080)
    game = {"left": 400, "top": 100, "width": 1200, "height": 800}
    res = dock.window_dock(["game", "champ"], game, mon)
    assert res["mode"] == "dock", res
    rects = res["rects"]
    assert "game" in rects and "champ" in rects
    for name, (x, y, w, h) in rects.items():
        assert w >= 160 and h == 800 and y == 100, (name, rects[name])
    # 左右各一个：champ 在左外侧、game 在右外侧，都不进入游戏矩形 [400,1600]
    cx, cy, cw, ch = rects["champ"]
    gx, gy, gw, gh = rects["game"]
    assert cx + cw <= 400 and gx >= 1600, rects
    # 只有左侧留白：两个面板同侧上下分，不重叠
    game2 = {"left": 200, "top": 100, "width": 1720, "height": 800}
    res2 = dock.window_dock(["game", "champ"], game2, mon)
    assert res2["mode"] == "dock"
    r2 = res2["rects"]
    assert all(x + w <= 200 for x, y, w, h in r2.values()), r2
    (_, y1, _, h1), (_, y2, _, h2) = sorted(r2.values(), key=lambda t: t[1])
    assert y1 == 100 and abs((y2) - (y1 + h1 + 4)) < 2 and y2 + h2 <= 901, r2
    # 全屏或无左右留白：edge，不返回 dock rects
    res3 = dock.window_dock(["game", "champ"], {"left": 0, "top": 0, "width": 1920, "height": 1080}, mon)
    assert res3["mode"] == "edge" and not res3["rects"]
    res4 = dock.window_dock(["game"], {"left": 8, "top": 40, "width": 1904, "height": 1040}, mon)
    assert res4["mode"] == "edge"
    er = dock.edge_dock(["game", "champ"], mon)
    assert er and all(x >= 0 and x + w <= 1920 and y >= 0 and y + h <= 1080 for x, y, w, h in er.values())
    tab = dock.edge_tab_rect(mon)
    assert tab[0] == 0 and tab[2] == 30 and tab[1] > 0
    # 局内侧栏停靠时不能撑满整列游戏高度：内容短就按内容收紧，内容高才封顶到槽位
    from pathlib import Path
    from app.ui.overlay.gamepanel import GameSideOverlay

    fit = GameSideOverlay._fit_dock_height
    assert fit(403, 920) == 403, "侧栏内容只有 403px 时应收紧到 403px，不留底部空白"
    assert fit(1200, 920) == 920, "内容超过停靠槽时封顶到槽高"
    assert fit(10, 920) == 180, "内容极少时保留最小可读高度"
    gp_src = (Path(__file__).resolve().parent.parent / "app" / "ui" / "overlay" / "gamepanel.py").read_text(encoding="utf-8")
    assert "def _apply_dock_geometry" in gp_src and "def _fit_dock_height" in gp_src


def check_first_recommend_pick_rate() -> None:
    """推荐首选不能给选取率 0.0%/未知的候选（冰寒 0.0% 还当首选的问题）。"""
    from app.services.dataset import get_dataset
    from app.services.recommender import (
        MIN_FIRST_PICK, CandidateEval, PickState, Recommender, choose_first,
    )

    low = CandidateEval({"id": 1, "name": "冰寒"}, score=90, pick_rate=0.0, stage_wr=0.387, tier="D")
    good = CandidateEval({"id": 2, "name": "可靠武器"}, score=60, pick_rate=0.005, stage_wr=0.4488, tier="B")
    assert choose_first([low, good]) is good
    unknown = CandidateEval({"id": 3, "name": "未知"}, score=95, pick_rate=None, stage_wr=0.50)
    assert choose_first([unknown, good]) is good
    # 全部低于 0.1%：宁可不标“推荐首选”，也不硬推 0.0% 候选
    weak = CandidateEval({"id": 4, "name": "A"}, score=90, pick_rate=0.0002, stage_wr=0.40)
    better = CandidateEval({"id": 5, "name": "B"}, score=50, pick_rate=0.0001, stage_wr=0.45)
    assert choose_first([weak, better]) is None
    # 三项都没有选取率数据时才按胜率兜底
    unk1 = CandidateEval({"id": 6, "name": "A"}, score=90, pick_rate=None, stage_wr=0.41)
    unk2 = CandidateEval({"id": 7, "name": "B"}, score=50, pick_rate=None, stage_wr=0.46)
    assert choose_first([unk1, unk2]) is unk2

    ds = get_dataset()
    rec = Recommender(ds)
    ids = []
    for name in ("冰寒", "可靠武器", "没法力，没问题"):
        a = next((x for x in ds.augments if x["name"] == name), None)
        assert a is not None, name
        ids.append(a["id"])
    for c in ds.champions:
        evals = rec.evaluate(PickState(champion_id=c["id"], stage=1, candidates=ids, picked=[]))
        first = [e for e in evals if "推荐首选" in e.flags]
        if first:
            f = first[0]
            if f.pick_rate is not None:
                assert f.pick_rate >= MIN_FIRST_PICK, (c["name"], f.name, f.pick_rate)
            else:
                # 三项都没有选取率数据时按胜率兜底，不能按评分把 38% 的冰寒推上去
                assert all(e.pick_rate is None for e in evals), (c["name"], f.name)
                best_wr = max(evals, key=lambda e: e.stage_wr or 0)
                assert abs((f.stage_wr or 0) - (best_wr.stage_wr or 0)) < 1e-9, (c["name"], f.name)


def check_gamepanel_and_playstyles() -> None:
    """局内侧栏：只在局内显示；套路的关键海克斯/装备/召唤师技能字段完整。"""
    import types

    from app.services.overlay_policy import plan_overlays
    from app.services.builds import recommend_spells
    from app.services.dataset import get_dataset
    from app.services.playstyles import build_playstyles, champion_augments

    ov = types.SimpleNamespace(
        champ_select=True, augments=True, shop=True, post_game=True, game_panel=True
    )
    p = plan_overlays({"phase": "InProgress", "connected": True, "champion_id": 157}, ov)
    assert p.game and not p.champ
    p2 = plan_overlays({"phase": "ChampSelect", "connected": True}, ov)
    assert p2.champ and p2.game, "champ select shows side panel next to champ overlay"
    p3 = plan_overlays({"phase": "InProgress", "connected": False, "champion_id": 157}, ov)
    assert not p3.game

    ds = get_dataset()
    ps = build_playstyles(ds, 157, [3048], 4)
    assert len(ps) >= 3, ps
    for row in ps:
        assert row["title"] and row["augs"]
        keys = [a for a in row["augs"] if a.get("key")]
        assert len(keys) == 1, "exactly one critical augment per playstyle"
        assert row["item_count"] >= 0
    assert ps[0].get("picked"), "picked augment should highlight one playstyle"
    augs = champion_augments(ds, 157, 6)
    assert len(augs) >= 4 and augs[0].get("name")

    info = recommend_spells(157, 3, ds.champ(157))
    rows = info.get("rows") or []
    assert 1 <= len(rows) <= 3, info
    assert rows[0].get("label") and " + " in rows[0]["label"]
    if rows[0].get("wr") is not None:
        assert rows[0].get("pr") is not None and rows[0].get("ret") is not None


def check_bench_tier_colors() -> None:
    """备战席强度色：S 黄、A 金，B/C/D 灰。"""
    from app.ui.overlay.champselect import _bench_tier_color

    assert _bench_tier_color("S") == "#FFD54A"
    assert _bench_tier_color("A") == "#E7B04A"
    for t in ("B", "C", "D", "-"):
        assert _bench_tier_color(t) == "#8A93A3"


def check_ocr_tag_priority() -> None:
    """海克斯卡必须排在商店大图前面，否则卡出现时会被商店 OCR 压后。"""
    from app.services.ocr import OcrWorker

    assert OcrWorker.tag_priority("augments") < OcrWorker.tag_priority("champ_offer")
    assert OcrWorker.tag_priority("augments") < OcrWorker.tag_priority("shop")
    q = {"shop": (None, 100.0), "augments": (None, 99.0)}
    picked = min(q, key=lambda t: (OcrWorker.tag_priority(t), -q[t][1]))
    assert picked == "augments", picked


def check_shop_open_requires_confident_augments() -> None:
    """商店开着时允许探测海克斯，但只有三张卡名逐字命中才能发布。"""
    from app.services.screen import DEFAULT_REGIONS

    names = ["海克斯甲", "海克斯乙", "海克斯丙"]

    class St:
        candidates: list = []
        pending_pick: list = []
        picked: list = []
        shop_open = True
        augment_visible = True
        stage = 1
        ocr_text = ""
        ocr_ms = 0.0
        ocr_backend = ""
        ocr_seen = 0.0

    obj = types.SimpleNamespace(
        st=St(), _regions=dict(DEFAULT_REGIONS), _augment_names=names,
        _name_to_id={n: i + 1 for i, n in enumerate(names)},
        _augment_positions={}, _augment_confident=False,
        _augment_raw_frame=None, _aug_hide_until=0.0,
        _last_candidate_seen=0.0, _empty_hits=0, _empty_since=0.0,
        _candidate_pos={},
        log=types.SimpleNamespace(emit=lambda *a: None),
        ds=types.SimpleNamespace(aug=lambda aid: {"name": names[int(aid) - 1]}),
    )
    obj._augment_read = types.MethodType(GameSession._augment_read, obj)
    obj._on_ocr = types.MethodType(GameSession._on_ocr, obj)
    obj._update_candidates = lambda found, immediate=False: setattr(obj.st, "candidates", list(found))
    obj._note_empty_augment = lambda: None
    reg = DEFAULT_REGIONS["augments"]
    W, H = 1000, 400

    def line(text, nx, ny):
        cx = (nx - reg.x) / reg.w * W
        cy = (ny - reg.y) / reg.h * H
        return Line(text, conf=0.96, x=int(cx - 20), y=int(cy - 8), w=40, h=16)

    # 商店开着时只读到 2 张：不能发布，否则装备名/卡面描述可能被当成海克斯
    GameSession._on_ocr(obj, OcrResult(
        lines=[line("海克斯甲", 0.28, 0.36), line("海克斯乙", 0.50, 0.36)],
        tag="augments", img_w=W, img_h=H,
    ))
    assert obj.st.candidates == [], "shop-open weak match must not publish"

    # 三张逐字命中：允许发布（卡出现、商店还开着也不能整轮漏掉）
    GameSession._on_ocr(obj, OcrResult(
        lines=[
            line("海克斯甲", 0.28, 0.36),
            line("海克斯乙", 0.50, 0.36),
            line("海克斯丙", 0.72, 0.36),
        ],
        tag="augments", img_w=W, img_h=H,
    ))
    assert obj.st.candidates == [1, 2, 3], obj.st.candidates


def check_shop_drag_expires() -> None:
    """拖动时若丢失 release，不能让 _drag 永久残留并挡住之后所有商店显示。"""
    from app.ui.overlay.shop import ShopOverlay

    obj = types.SimpleNamespace(_drag=(0, 0), _drag_start=None, _drag_ts=time.monotonic() - 10)
    assert not ShopOverlay.dragging(obj)
    assert obj._drag is None
    obj = types.SimpleNamespace(_drag=(0, 0), _drag_start=None, _drag_ts=time.monotonic())
    assert ShopOverlay.dragging(obj)


def check_shop_block_does_not_stick() -> None:
    """pending_pick 不能每帧把商店封锁期续到未来，否则点完卡商店永远不弹。"""
    from app.ui.overlay.hud import HudManager

    assert HudManager._shop_block_deadline({"candidates": []}, 10.0, 0.0) == 0.0
    assert HudManager._shop_block_deadline({"pending_pick": [1, 2, 3]}, 10.0, 0.0) == 0.0
    assert HudManager._shop_block_deadline({"candidates": [1, 2, 3]}, 10.0, 0.0) == 10.9
    assert HudManager._shop_block_deadline({"candidates": [1]}, 10.0, 12.0) == 12.0


def check_pending_pick_expires() -> None:
    """点卡后的 pending_pick 必须有 TTL，否则下一轮不推进、商店 OCR 也会被跳过。"""
    class St:
        candidates = [1, 2, 3]
        pending_pick = []
        picked = []
        stage = 1
        shop_open = False
        augment_visible = True

    obj = types.SimpleNamespace(
        st=St(), _regions={}, _augment_names=[], _name_to_id={},
        _candidate_pos={1: (0.3, 0.47), 2: (0.5, 0.47), 3: (0.7, 0.47)},
        _last_candidate_seen=time.time(), _empty_hits=0, _empty_since=0.0,
        _emit=lambda *a, **k: None, _last_pick_ts=0.0, _aug_hide_until=0.0,
        ds=types.SimpleNamespace(aug=lambda aid: {"name": "A"}),
    )
    obj.card_at = lambda x, y: GameSession.card_at(obj, x, y)
    obj._is_pool_rewriter = lambda aid: False
    GameSession.mark_picked_external(obj, 0.5, 0.5)
    assert obj.st.pending_pick == [1, 2, 3]
    assert obj._pending_until > time.time()
    obj.st.candidates = []
    obj._last_lcu = time.time()
    obj._last_screen = time.time()
    obj.s = types.SimpleNamespace(perf=lambda: {"ocr_interval_ms": 1000})
    obj._poll_lcu = lambda: None
    obj._poll_screen = lambda: None
    obj._pending_until = time.time() - 0.1
    GameSession._tick(obj)
    assert obj.st.pending_pick == [], "pending_pick did not expire"


def check_shop_groups_and_synergy() -> None:
    """核心出装必须按流派分组；没选海克斯时联动页也要有可读内容，不能空白。"""
    from app.services.dataset import get_dataset
    from app.services.recommender import PickState, Recommender

    ds = get_dataset()
    rec = Recommender(ds)
    builds = rec.item_builds(PickState(champion_id=10, stage=2, picked=[]))  # 凯尔
    titles = [g.get("title") for g in builds.get("core_groups") or []]
    assert "特效流" in titles and len(titles) >= 2, titles
    # 所有核心装备只能属于一个分组，不能在两个组里重复出现
    ids = [int(it.get("id") or 0) for g in builds.get("core_groups") or [] for it in g.get("items") or []]
    assert len(ids) == len(set(ids)), "core item duplicated across groups"
    # 没选海克斯时不能拿“全英雄通用联动”硬凑联动页
    assert not (builds.get("synergy") or []), "no picked augment -> no fake synergy"
    # 选一个与该英雄有有效 itemLinks 的海克斯，联动页必须只显示与它相关的装备
    # （不同版本统计快照里首个 itemLink 可能因样本/装备过滤而不可用，逐个找有效项）
    links = ds.detail(10).get("itemLinks") or []
    aug_ids = []
    for l in links:
        aid = int(l.get("aug") or 0)
        if aid and aid not in aug_ids:
            aug_ids.append(aid)
    assert aug_ids, "dataset has no itemLinks for champion 10"
    synergy = []
    for aid in aug_ids:
        synergy = rec.item_builds(PickState(champion_id=10, stage=2, picked=[aid])).get("synergy") or []
        if synergy:
            break
    assert synergy, "picked augment synergy is empty"
    assert all(r.get("sub", "").startswith("联动") for r in synergy), [r.get("sub") for r in synergy]
    sids = [int(r.get("id") or 0) for r in synergy]
    assert len(sids) == len(set(sids)), "synergy item duplicated"


def check_champ_team_skips_local() -> None:
    from app.ui.overlay.hud import HudManager

    obj = types.SimpleNamespace()
    rows = HudManager._players_from_state(obj, {
        "my_team": [
            {"is_local": True, "name": "Zeus", "summoner_id": 1},
            {"is_local": False, "name": "队友A", "summoner_id": 2},
        ],
        "party": [2],
    })
    assert len(rows) == 1
    assert rows[0]["name"] == "队友A"
    assert rows[0]["premade"] == 0


def check_champ_name_fallback() -> None:
    from app.services.lcu import parse_champ_select

    parsed = parse_champ_select({
        "localPlayerCellId": 0,
        "myTeam": [
            {"cellId": 0, "summonerId": 1, "gameName": "Zeus", "tagLine": "64937"},
            {"cellId": 1, "summonerId": 2, "summonerName": "队友A"},
        ],
        "theirTeam": [],
        "benchChampions": [],
        "actions": [],
    })
    assert parsed["my_team"][0]["name"] == "Zeus#64937"
    assert parsed["my_team"][1]["name"] == "队友A"


def check_current_champion_without_completed_action() -> None:
    """ARAM 里当前英雄已选中但 action 未 completed 时，也不能把当前英雄漏掉。"""
    from app.services.lcu import parse_champ_select

    parsed = parse_champ_select({
        "localPlayerCellId": 0,
        "myTeam": [
            {"cellId": 0, "summonerId": 1, "championId": 0},
            {"cellId": 1, "summonerId": 2, "championId": 0},
        ],
        "theirTeam": [],
        "benchChampions": [{"championId": 30}, {"championId": 63}],
        "actions": [[{"type": "pick", "actorCellId": 0, "championId": 161, "completed": False}]],
    })
    assert parsed["my_champion"] == 161
    assert parsed["my_team"][0]["champion"] == 161
    assert parsed["pick_locked"] is False

    locked = parse_champ_select({
        "localPlayerCellId": 0,
        "myTeam": [{"cellId": 0, "summonerId": 1, "championId": 161}],
        "theirTeam": [],
        "benchChampions": [],
        "actions": [[{"type": "pick", "actorCellId": 0, "championId": 161, "completed": True}]],
    })
    assert locked["pick_locked"] is True


def check_champ_identity_fallback() -> None:
    """锁定后 myTeam.championId 为空时，用 my-selection/current-champion 兜底。"""
    class Client:
        def my_selection(self):
            return {"championId": 10}

        def current_champion(self):
            return 0

        def summoner_by_id(self, sid):
            return {"gameName": "队友B", "tagLine": "12345"}

    obj = types.SimpleNamespace(
        client=Client(), _last_champ_probe=0.0, _summoner_names={},
    )
    parsed = {
        "my_champion": 0,
        "my_team": [
            {"is_local": True, "name": "Zeus", "summoner_id": 1, "champion": 0},
            {"is_local": False, "name": "", "summoner_id": 2, "champion": 0},
        ],
    }
    GameSession._fill_champ_select_identity(obj, parsed)
    assert parsed["my_champion"] == 10
    assert parsed["my_team"][0]["champion"] == 10
    assert parsed["my_team"][1]["name"] == "队友B#12345"


def check_automation_defaults_off() -> None:
    """首次启动自动化必须全部关闭（与 README 风险须知一致），且不得再被旧迁移强制打开。"""
    from app.core.config import AutomationSettings, Settings

    a = AutomationSettings()
    assert not any((a.enabled, a.auto_accept, a.auto_honor, a.auto_play_again)), a
    s = Settings()
    assert not any((s.automation.enabled, s.automation.auto_accept, s.automation.auto_honor, s.automation.auto_play_again))
    # 旧配置全关：保持全关（旧版本会错误迁移成全部开启）
    s2 = Settings.from_dict({"automation": {"enabled": False, "auto_accept": False, "auto_honor": False, "auto_play_again": False}})
    assert not any((s2.automation.enabled, s2.automation.auto_accept, s2.automation.auto_honor, s2.automation.auto_play_again))
    # 总开关开着但子项全关：不再被强制改成全开
    s3 = Settings.from_dict({"automation": {"enabled": True, "auto_accept": False, "auto_honor": False, "auto_play_again": False}})
    assert s3.automation.enabled and not any((s3.automation.auto_accept, s3.automation.auto_honor, s3.automation.auto_play_again))
    # 用户显式开启时正常保留
    s4 = Settings.from_dict({"automation": {"enabled": True, "auto_accept": True, "auto_honor": True, "auto_play_again": True}})
    assert all((s4.automation.enabled, s4.automation.auto_accept, s4.automation.auto_honor, s4.automation.auto_play_again))


def check_dev_mode_hidden() -> None:
    """公开版设置页不应再出现隐藏的“开发者模式”入口。"""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    txt = (root / "app" / "ui" / "pages" / "settings.py").read_text(encoding="utf-8")
    assert "点击 5 次开启开发者模式" not in txt
    assert "开发者模式：已开启" not in txt
    assert "dev_mode" not in txt.replace("旧版关于页隐藏的连点 5 次开关实际没有对应功能", "")


def check_dataset_snapshot_current() -> None:
    """数据包需跟到当前公开统计快照（2026-12-20，26.24 / DDragon 16.24.1），含 26.24 新银海克斯闪光弹。"""
    from pathlib import Path
    from app.services.dataset import get_dataset

    ds = get_dataset()
    meta = ds.meta or {}
    assert meta.get("patch") == "26.24", meta.get("patch")
    assert meta.get("ddragon") == "16.24.1", meta.get("ddragon")
    assert str(meta.get("dataDate") or "") >= "2026-12-20", meta.get("dataDate")
    counts = meta.get("counts") or {}
    assert int(counts.get("champions") or 0) >= 170 and int(counts.get("augments") or 0) >= 230, counts
    assert ds.champ(157) and ds.champ(157).get("wr") is not None
    assert len(ds.augments) >= 230

    # 银色海克斯「闪光弹」（id 1187）与「闪闪现现」必须随库分发：名称/品质/描述/图标/样本/适配都要有
    root = Path(__file__).resolve().parent.parent
    flash = next((a for a in ds.augments if int(a.get("id") or 0) == 1187), None)
    assert flash is not None and flash.get("name") == "闪光弹", "缺少银色海克斯 闪光弹"
    assert flash.get("rarity") == "silver", flash.get("rarity")
    assert "闪现" in str(flash.get("desc") or ""), flash.get("desc")
    assert flash.get("wr") is not None and int(flash.get("n") or 0) > 0, flash
    assert flash.get("icon") and (root / "app" / "data" / str(flash["icon"])).exists(), flash.get("icon")
    assert any(
        "1187" in ((det or {}).get("all") or {}) for det in (ds.hero_details or {}).values()
    ), "闪光弹缺少英雄维度适配数据"
    shiny = next((a for a in ds.augments if a.get("name") == "闪闪现现"), None)
    assert shiny is not None and shiny.get("rarity") == "silver", shiny
    assert (root / "app" / "data" / str(shiny.get("icon") or "")).exists(), shiny.get("icon")


def check_rewards_missions_and_claims() -> None:
    """任务进度（多目标）、SELECT_REWARDS 任务领取、lol-rewards 待选奖励、事件领取。"""
    from app.services import rewards

    class Client:
        def __init__(self):
            self.puts = []
            self.posts = []
            self.gets = []

        def get(self, path, timeout=1.6):
            self.gets.append(path)
            if path == "/lol-missions/v1/missions":
                return [
                    {
                        "id": "m1", "status": "IN_PROGRESS", "title": "每日首胜",
                        "objectives": [
                            {"description": "完成 3 场对局", "progress": {"currentProgress": 1, "totalCount": 3}},
                            {"description": "赢得 2 场", "progress": {"currentProgress": 0, "totalCount": 2}},
                        ],
                        "rewards": [{"description": "蓝色精粹 50", "rewardGroup": "x"}],
                    },
                    {
                        "id": "m2", "status": "SELECT_REWARDS", "title": "周任务",
                        "rewardStrategy": {"selectMaxGroupCount": 1},
                        "rewardGroup": "grp-a", "rewardGroupSelected": False,
                        "rewards": [
                            {"rewardGroup": "grp-a", "description": "海克斯宝箱", "rewardGroupSelected": False},
                            {"rewardGroup": "grp-b", "description": "钥匙", "rewardGroupSelected": False},
                        ],
                    },
                    {"id": "m3", "status": "CLAIMED", "title": "已完成", "rewards": [{"description": "已发"}]},
                ]
            if path.startswith("/lol-rewards/v1/grants"):
                return [{
                    "info": {"id": "grant-1", "rewardGroupId": "rg-1", "status": "PENDING_SELECTION"},
                    "rewardGroup": {
                        "id": "rg-1", "localizations": {"zh_CN": "海克斯宝箱"},
                        "selectionStrategyConfig": {"minSelectionsAllowed": 1, "maxSelectionsAllowed": 1},
                        "rewards": [
                            {"id": "r1", "itemId": "1", "itemType": "CHEST", "quantity": 1},
                            {"id": "r2", "itemId": "2", "itemType": "KEY", "quantity": 1},
                        ],
                    },
                }]
            if path == "/lol-event-hub/v1/events":
                return [{"eventId": "ev1", "eventInfo": {"eventName": "通行证", "unclaimedRewardCount": 2, "endDate": "2027-01-01T00:00:00Z"}}]
            if path == "/lol-loot/v1/player-loot-map":
                return {}
            if path == "/lol-loot/v1/player-loot":
                return []
            return None

        def put(self, path, body=None, timeout=2.0):
            self.puts.append((path, body))
            return True, {}

        def post(self, path, body=None, timeout=2.0):
            self.posts.append((path, body))
            return True, {}

    c = Client()
    ms = rewards.missions(c)
    by_id = {m["id"]: m for m in ms}
    assert ms[0]["id"] == "m2" and by_id["m2"]["claimable"] is True, ms
    assert by_id["m1"]["progress"] == "1/3 · 0/2" and len(by_id["m1"]["objectives"]) == 2, by_id["m1"]
    assert by_id["m1"]["done"] is False and by_id["m1"]["claimable"] is False
    assert by_id["m3"]["done"] is True and by_id["m3"]["claimed"] is True

    grants = rewards.reward_grants(c)
    assert len(grants) == 1 and grants[0]["name"] == "海克斯宝箱" and grants[0]["maxSelections"] == 1, grants

    n, msg = rewards.claim_all(c)
    assert n == 4, (n, msg)  # 任务 1 + 奖励 1 + 事件 2
    assert ("/lol-missions/v1/player/m2", {"rewardGroups": ["grp-a"]}) in c.puts, c.puts
    assert any(p == "/lol-rewards/v1/grants/grant-1/select"
               and b == {"grantId": "grant-1", "rewardGroupId": "rg-1", "selections": ["r1"]}
               for p, b in c.posts), c.posts
    assert any(p == "/lol-event-hub/v1/events/ev1/reward-track/claim-all" for p, _ in c.posts), c.posts
    assert "任务 1" in msg and "奖励 1" in msg and "事件 2" in msg, msg

    n2, msg2 = rewards.claim_mission_rewards(c, "m2")
    assert n2 == 1 and "已领取" in msg2, msg2


def check_home_recent_and_alignment_ui_source() -> None:
    """首页最近战绩不再显示无标签伤害数字；详情表头/数值同列对齐；无边框提醒与技能文案。"""
    from pathlib import Path
    from types import SimpleNamespace
    from app.services.history import is_mvp_record

    root = Path(__file__).resolve().parent.parent
    home = (root / "app" / "ui" / "pages" / "home.py").read_text(encoding="utf-8")
    assert 'rec.damage' not in home, "首页最近战绩不应再显示伤害数字"
    assert "is_mvp_record(rec" in home and 'Chip("MVP"' in home

    # MVP 判定：胜方综合评分最高者是本人 → True；输方最佳/数据不足 → False
    def p(puuid, team, dmg, k=0, a=0, d=0, champ=1):
        return {"puuid": puuid, "team": team, "damage": dmg, "kills": k, "assists": a,
                "deaths": d, "champion": champ, "name": puuid}

    rec_win = SimpleNamespace(players=[p("me", 1, 9000), p("t1", 1, 3000), p("e1", 2, 8000)],
                              me_puuid="me", win=True, champion_id=1)
    assert is_mvp_record(rec_win) is True
    rec_not = SimpleNamespace(players=[p("me", 1, 2000), p("t1", 1, 9000), p("e1", 2, 8000)],
                              me_puuid="me", win=True, champion_id=1)
    assert is_mvp_record(rec_not) is False
    rec_lose = SimpleNamespace(players=[p("me", 1, 9000), p("e1", 2, 5000), p("e2", 2, 8000)],
                               me_puuid="me", win=False, champion_id=1)
    assert is_mvp_record(rec_lose) is False
    assert is_mvp_record(SimpleNamespace(players=[], me_puuid="", win=True, champion_id=1)) is False

    hist = (root / "app" / "ui" / "pages" / "history.py").read_text(encoding="utf-8")
    assert "block.addWidget(self._team_summary(title, team, stats))" in hist, "队伍汇总应单独整行显示"
    assert "block.addWidget(self._header_row(ws))" in hist, "表头不能 AlignLeft 收缩"
    assert "ElideLabel(stats" not in hist, "队伍汇总不应再用省略号截断"
    assert "lb.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)" in hist
    # 海克斯图标：过滤 0 占位 + 悬浮提示名称
    assert 'ic.setToolTip(f"海克斯：{nm}"' in hist and "_valid_aug_ids" in hist
    from app.services.history import record_from_match_history
    fake_game = {
        "gameId": 1, "gameCreation": 1700000000000, "gameDuration": 600,
        "participantIdentities": [{"participantId": 1, "player": {"puuid": "me", "gameName": "我", "tagLine": "1"}}],
        "participants": [{
            "participantId": 1, "championId": 157, "teamId": 100, "spell1Id": 4, "spell2Id": 7,
            "stats": {"win": True, "kills": 1, "deaths": 2, "assists": 3, "totalDamageDealtToChampions": 1000,
                      "playerAugment1": 2072, "playerAugment2": 0, "playerAugment3": 0, "item0": 1001},
        }],
    }
    rec_fake = record_from_match_history(fake_game, "me")
    assert rec_fake is not None and rec_fake.augments == [2072], rec_fake.augments if rec_fake else None

    tb = (root / "app" / "ui" / "pages" / "toolbox.py").read_text(encoding="utf-8")
    assert "开启宝箱" not in tb and "def open_chests" not in (root / "app" / "services" / "rewards.py").read_text(encoding="utf-8")
    assert "第 1 选白银偏多" not in tb
    assert "AUG_TRANS" in tb and "_odds_segs" in tb and "conditional_odds" in tb and "Segmented(" in tb
    from app.ui.pages.toolbox import conditional_odds
    base = conditional_odds((0, 0, 0, 0))
    assert base is not None and abs(base[0][0] - 11.5) < 0.05 and abs(base[0][1] - 60.7) < 0.05
    s1 = conditional_odds((1, 0, 0, 0))  # 第 1 选白银 → 第 2 选概率应为 2.7 / 57.0 / 40.2
    assert s1 is not None
    assert abs(s1[1][0] - 2.7) < 0.05 and abs(s1[1][1] - 57.0) < 0.15 and abs(s1[1][2] - 40.2) < 0.15, s1[1]
    s12 = conditional_odds((1, 2, 0, 0))  # 第 1 选白银、第 2 选黄金 → 第 3/4 选条件概率
    assert s12 is not None and abs(s12[2][0] - 28.4) < 0.15 and abs(s12[2][1] - 43.7) < 0.15 and abs(s12[2][2] - 28.0) < 0.15, s12[2]
    assert abs(s12[3][0] - 30.3) < 0.2 and abs(s12[3][1] - 45.1) < 0.2 and abs(s12[3][2] - 24.6) < 0.2, s12[3]
    for row in s1 + s12:
        assert abs(sum(row) - 100.0) < 0.15, row
    # 第 3 选已知（前两轮未选）也应通过条件归一化给出第 2 选的反推概率
    s3 = conditional_odds((0, 0, 2, 0))
    assert s3 is not None and abs(sum(s3[1]) - 100.0) < 0.15

    home = (root / "app" / "ui" / "pages" / "home.py").read_text(encoding="utf-8")
    assert 'grid.addWidget(_cell("总开关"' in home and "pos = i + 1" in home
    assert "breakpoint=1200" in home
    assert "class AutoGrid" in home
    assert 'trust_chip = Chip("不注入 · 不读内存", "#3FBF8F", "#173F33", size=11)' in home
    assert 'T().accent_soft, size=10)' in home and "chip.setFixedHeight(28)" in home

    mw = (root / "app" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "def _hotkey_card" in mw and "def sync_hotkey_card" in mw and "h >= 850" in mw
    assert "悬浮窗快捷键" in mw
    assert "self._rz_apply_timer" in mw and "_apply_rz_pending" in mw, "拖边框缩放应做节流"
    assert "et not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease)" in mw
    assert "self._scale_timer.setInterval(120)" in mw, "壁纸缩放应防抖"

    # 大区互通：删除“联盟四区”胶囊，区服名差异化颜色（RichText + 调色板）
    reg = (root / "app" / "ui" / "dialogs" / "region.py").read_text(encoding="utf-8")
    assert "联盟四区" not in reg, "对话框不应再显示联盟四区胶囊"
    assert "self.chip" not in reg and "server_color(" in reg and "RichText" in reg
    from app.services import regions
    cols = {regions.server_color(x) for x in regions.LEAGUES["联盟四区"]}
    assert len(cols) == len(regions.LEAGUES["联盟四区"]), cols

    # 赛季汇总与列表间距缩小
    assert "block.setSpacing(2)" in hist and "w.setFixedHeight(20)" in hist and "h.setContentsMargins(7, 0, 7, 0)" in hist

    # 英雄卡头像与胜率间距收紧（44px 头像 + bottom-38/-22）
    ch = (root / "app" / "ui" / "pages" / "champions.py").read_text(encoding="utf-8")
    assert "QRectF(r.x() + 10, r.y() + 8, 44, 44)" in ch and "r.bottom() - 38" in ch and "r.bottom() - 22" in ch

    wd = (root / "app" / "ui" / "widgets.py").read_text(encoding="utf-8")
    assert "setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)" in wd
    st = (root / "app" / "ui" / "pages" / "settings.py").read_text(encoding="utf-8")
    assert "setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)" in st
    assert "borderless_reminder" in st

    main = (root / "app" / "main.py").read_text(encoding="utf-8")
    assert "BorderlessReminderDialog" in main
    dlg = (root / "app" / "ui" / "dialogs" / "borderless.py").read_text(encoding="utf-8")
    assert "不再重复提醒" in dlg and "borderless_reminder = False" in dlg
    gp = (root / "app" / "ui" / "overlay" / "gamepanel.py").read_text(encoding="utf-8")
    # 游戏内不再显示召唤师技能推荐框（键位/技能推荐/scope chip/spell_box 全部移除）
    assert "recommend_spells" not in gp and "spell_box" not in gp and "_render_spells" not in gp, "局内侧栏仍残留召唤师技能推荐"
    assert "键位与召唤师技能" not in gp and "scope_chip" not in gp and "key_lbl" not in gp
    assert "build_playstyles" in gp and "_render_style" in gp, "套路/海克斯内容应保留"


def check_auto_accept_toast_once() -> None:
    """同一次 ReadyCheck 只自动接受并提示一次；阶段切回（重置标记）后才再次提示。"""
    from app.services.session import GameSession

    class Client:
        def __init__(self):
            self.accepts = 0

        def ready_check(self):
            return {"state": "InProgress"}

        def accept_ready_check(self):
            self.accepts += 1
            return True, {}

    c = Client()
    toasts = []
    logs = []
    obj = types.SimpleNamespace(
        client=c,
        s=types.SimpleNamespace(automation=types.SimpleNamespace(enabled=True, auto_accept=True, accept_delay_ms=0)),
        _ready_accepted=False,
        toast=types.SimpleNamespace(emit=toasts.append),
        log=types.SimpleNamespace(emit=lambda *a: logs.append(a)),
        _sleep=lambda ms: None,
    )
    for _ in range(5):
        GameSession._automate(obj, "ReadyCheck")
    assert c.accepts == 1 and toasts == ["已自动接受对局"], (c.accepts, toasts)
    obj._ready_accepted = False  # 模拟阶段离开再进入 ReadyCheck
    GameSession._automate(obj, "ReadyCheck")
    assert c.accepts == 2 and len(toasts) == 2, (c.accepts, toasts)


def check_session_background_workers() -> None:
    """LCU 轮询与屏幕捕获必须在后台线程，不能在 UI 主线程同步执行；低配间隔要降载。"""
    import re
    import threading
    from pathlib import Path
    from app.services.session import GameSession, _LcuPoller

    src = Path(__file__).resolve().parent.parent / "app" / "services" / "session.py"
    text = src.read_text(encoding="utf-8")
    assert "class _LcuPoller(threading.Thread)" in text and "class _ScreenPoller(threading.Thread)" in text
    tick_body = text.split("    def _tick(self) -> None:", 1)[1].split("    def _emit(", 1)[0]
    assert "_poll_lcu(" not in tick_body, "_tick 不应在主线程同步轮询 LCU"
    assert "_poll_screen(" not in tick_body, "_tick 不应在主线程同步抓屏"
    start_body = text.split("    def start(self) -> None:", 1)[1].split("    def stop(", 1)[0]
    assert "_LcuPoller(self)" in start_body and "_ScreenPoller(self)" in start_body
    assert "_discover()" not in start_body, "首次发现/历史导入也不能阻塞 start()"
    honor_body = text.split("    def _maybe_honor(self) -> None:", 1)[1].split("    def _play_again(", 1)[0]
    assert "QTimer.singleShot(" not in honor_body and "threading.Timer" in honor_body
    assert "se._poll_screen(cap)" in text

    def mk(tier, lite, very, phase, candidates=False):
        interval_ms = {"low": 280, "balanced": 140, "high": 110}[tier]
        return types.SimpleNamespace(
            s=types.SimpleNamespace(
                perf=lambda: {"ocr_interval_ms": interval_ms, "tier": tier},
                overlay=types.SimpleNamespace(champ_select=True, augments=True),
            ),
            _lite=lite, _very_lite=very, st=types.SimpleNamespace(phase=phase, candidates=candidates),
        )

    def near(a, b):
        return abs(float(a) - float(b)) < 1e-6

    assert near(GameSession._screen_interval(mk("balanced", True, True, "InProgress", False)), 0.17)
    assert near(GameSession._screen_interval(mk("balanced", True, True, "InProgress", True)), 0.20)
    assert near(GameSession._screen_interval(mk("balanced", True, False, "InProgress", False)), 0.10)
    assert near(GameSession._screen_interval(mk("balanced", True, False, "InProgress", True)), 0.14)
    assert near(GameSession._screen_interval(mk("balanced", False, False, "InProgress", False)), 0.07)
    assert near(GameSession._screen_interval(mk("balanced", False, False, "InProgress", True)), 0.12)
    assert near(GameSession._screen_interval(mk("low", True, True, "InProgress", False)), 0.28)
    assert near(GameSession._screen_interval(mk("low", True, True, "ChampSelect", False)), 0.15)
    assert near(GameSession._screen_interval(mk("balanced", True, True, "ChampSelect", False)), 0.16)
    assert near(GameSession._screen_interval(mk("balanced", False, False, "ChampSelect", False)), 0.07)

    # 真实线程冒烟：_LcuPoller 的回调不在主线程执行
    main_ident = threading.get_ident()
    called = []
    fake = types.SimpleNamespace(
        _last_lcu=0.0,
        _poll_lcu=lambda: called.append(threading.get_ident()),
        st=types.SimpleNamespace(last_error=""),
    )
    poller = _LcuPoller(fake)
    poller.start()
    time.sleep(0.08)
    poller.stop()
    poller.join(0.5)
    assert called and all(t != main_ident for t in called), (called, main_ident)


def check_client_redetect_and_discovery() -> None:
    """首页重新检测按钮、自定义盘符发现、失联自动重连。"""
    import tempfile
    from pathlib import Path
    from app.services import lcu
    from app.services.session import GameSession

    root = Path(__file__).resolve().parent.parent
    home = (root / "app" / "ui" / "pages" / "home.py").read_text(encoding="utf-8")
    assert "重新检测客户端" in home and "_redetect_client" in home and "redetect_btn" in home
    assert "self.session, \"redetect_client\"" in home
    lcu_src = (root / "app" / "services" / "lcu.py").read_text(encoding="utf-8")
    assert "def invalidate_discovery_cache" in lcu_src and "DRIVE_ROOT_NAMES" in lcu_src
    assert "def _available_drives" in lcu_src and "def _find_lockfiles_on_drives" in lcu_src
    assert "LAST_DISCOVER_NOTE" in lcu_src
    assert "for drive in (\"C:\", \"D:\", \"E:\", \"F:\")" not in lcu_src, "盘符不能写死 C~F"
    sess_src = (root / "app" / "services" / "session.py").read_text(encoding="utf-8")
    assert "def redetect_client" in sess_src and "_client_fail_count >= 3" in sess_src
    assert "客户端连接失联，正在自动重新检测" in sess_src

    # 发现逻辑：自定义盘符/中文子目录 + 限制深度扫描能命中 lockfile；不存在时不再缓存 20 秒
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "WeGameApps" / "英雄联盟" / "LeagueClient"
        base.mkdir(parents=True)
        lf = base / "lockfile"
        lf.write_text("LeagueClient:12345:54321:secret-token:https", encoding="utf-8")
        found = lcu._scan_lockfiles_under([Path(td) / "WeGameApps"], depth=2)
        assert lf in found, found
        assert lcu.parse_lockfile(lf) == (54321, "secret-token")
        fast = lcu._find_lockfiles_fast([str(Path(td) / "WeGameApps" / "英雄联盟")])
        assert lf in fast, fast
        assert lcu._lock_in_dir(base) == lf
        lcu.invalidate_discovery_cache()
        # 不存在的目录扫描返回空（可重复调用，无负缓存阻塞）
        assert lcu._scan_lockfiles_under([Path(td) / "not-exist"], depth=2) == []
        assert lcu._lock_in_dir(Path(td) / "not-exist") is None

    # 失联自动重连：连续 3 次 phase 为空 → 丢弃旧 client、清零发现计时并告警
    class DeadClient:
        def phase(self):
            return ""

    logs = []
    emitted = []
    obj = types.SimpleNamespace(
        client=DeadClient(),
        _client_fail_count=0,
        st=types.SimpleNamespace(connected=True, last_error=""),
        _emit=lambda *a, **k: emitted.append(1),
        log=types.SimpleNamespace(emit=lambda *a: logs.append(a)),
        _last_discover=123.0,
        _last_lcu=123.0,
        _manual_redetect=False,
    )
    GameSession._poll_lcu(obj)
    GameSession._poll_lcu(obj)
    assert obj.client is not None and obj._client_fail_count == 2
    GameSession._poll_lcu(obj)
    assert obj.client is None and not obj.st.connected and obj._last_discover == 0.0 and obj._last_lcu == 0.0
    assert any("失联" in str(x) for x in logs), logs

    # 手动重新检测：清空旧 client/缓存并标记 manual，下一次轮询立即 discover，不等 5 秒
    called = []
    obj2 = types.SimpleNamespace(
        client=object(),
        _client_fail_count=2,
        _manual_redetect=False,
        st=types.SimpleNamespace(connected=True, last_error="旧错误"),
        _emit=lambda *a, **k: None,
        _last_discover=123.0,
        _last_lcu=123.0,
        _discover=lambda: called.append(1),
    )
    GameSession.redetect_client(obj2)
    assert obj2.client is None and not obj2.st.connected and obj2._manual_redetect is True
    assert obj2._last_discover == 0.0 and obj2._last_lcu == 0.0 and obj2.st.last_error == ""
    GameSession._poll_lcu(obj2)
    assert called == [1], called


def check_four_augments_hotkeys() -> None:
    """4 个海克斯一次识别全 + Alt+1/2/3 关闭浮层不被自动重显/备战席冲突。"""
    import types
    from pathlib import Path
    from app.services import hotkeys
    from app.services.dataset import get_dataset
    from app.services.ocr import Line, OcrResult, compact
    from app.services.screen import DEFAULT_REGIONS
    from app.services.session import GameSession

    root = Path(__file__).resolve().parent.parent
    reg = DEFAULT_REGIONS["augments"]
    assert reg.x <= 0.13 and reg.x + reg.w >= 0.87, reg
    sess_src = (root / "app" / "services" / "session.py").read_text(encoding="utf-8")
    assert "regions_schema = 3" in sess_src and "(0.19, 0.34, 0.62, 0.13)" in sess_src

    # 用截图实测 4 卡位置（1920×1080 下标题中心约 0.212/0.403/0.597/0.786）构造 OCR 结果
    ds = get_dataset()
    by_name = {a["name"]: int(a["id"]) for a in ds.augments}
    compact_names = {compact(a["name"]): a["name"] for a in ds.augments}
    obj = types.SimpleNamespace(
        _regions={"augments": reg}, _augment_names=list(by_name), _compact_name=compact_names, _name_to_id=by_name,
    )
    obj._augment_read = types.MethodType(GameSession._augment_read, obj)
    names4 = ["虚幻武器", "循环往复", "珠光手镯", "升级：贪欲九头蛇"]
    img_w, img_h = 1459, 140
    xs = [0.212, 0.403, 0.597, 0.786]
    lines = []
    for nm, ax in zip(names4, xs):
        cx = (ax - reg.x) / reg.w * img_w
        w = 95 if len(nm) >= 5 else 65
        lines.append(Line(text=nm, conf=0.95, x=int(cx - w / 2), y=60, w=w, h=16))
    res = OcrResult(lines=lines, img_w=img_w, img_h=img_h)
    ids, pos, confident = obj._augment_read(res)
    assert len(ids) == 4, ids
    assert by_name["升级：贪欲九头蛇"] in ids and by_name["虚幻武器"] in ids
    assert len(pos) == 4
    assert confident, "4 张高置信应可单帧直接发布"

    # OCR 把全角冒号/空格写歪时也要落到「升级：贪欲九头蛇」
    lines2 = [Line(text="升级: 贪欲九头蛇", conf=0.94, x=lines[3].x, y=60, w=lines[3].w, h=16)] + lines[:3]
    ids2, _, _ = obj._augment_read(OcrResult(lines=lines2, img_w=img_w, img_h=img_h))
    assert by_name["升级：贪欲九头蛇"] in ids2

    # 26.24 新银海克斯「闪光弹」/「闪闪现现」必须能被 OCR 命中到正确 id（不能被深红钴蓝闪光的模糊匹配抢走）
    assert by_name.get("闪光弹") == 1187, by_name.get("闪光弹")
    for new_name, new_id in (("闪光弹", 1187), ("闪闪现现", by_name.get("闪闪现现"))):
        assert new_id, new_name
        pair = [
            Line(text=new_name, conf=0.95, x=300, y=60, w=95, h=16),
            Line(text="虚幻武器", conf=0.95, x=620, y=60, w=95, h=16),
        ]
        got, _, _ = obj._augment_read(OcrResult(lines=pair, img_w=img_w, img_h=img_h))
        assert new_id in got and len(got) == 2, (new_name, got, new_id)
        # 品质后缀粘在卡名后（"闪光弹 白银"）也要正确识别
        pair2 = [
            Line(text=f"{new_name} 白银", conf=0.93, x=300, y=60, w=130, h=16),
            Line(text="虚幻武器", conf=0.95, x=620, y=60, w=95, h=16),
        ]
        got2, _, _ = obj._augment_read(OcrResult(lines=pair2, img_w=img_w, img_h=img_h))
        assert new_id in got2 and len(got2) == 2, (new_name, got2, new_id)

    # 热键冲突：默认 Alt+1/2/3 被悬浮窗占用后，备战席 Alt+1..5 不再响应这三个键
    ov = types.SimpleNamespace(hotkey_aug="Alt+1", hotkey_shop="Alt+2", hotkey_damage="Alt+3")
    assert hotkeys.claimed_alt_digits(ov) == {0x31, 0x32, 0x33}
    ov2 = types.SimpleNamespace(hotkey_aug="Alt+4", hotkey_shop="Ctrl+Q", hotkey_damage="Alt+5")
    assert hotkeys.claimed_alt_digits(ov2) == {0x34, 0x35}
    hk_src = (root / "app" / "services" / "hotkeys.py").read_text(encoding="utf-8")
    assert "claimed = claimed_alt_digits(self.s.overlay)" in hk_src and "if vk in claimed:" in hk_src

    # 手动关闭后抑制自动重显：hud 记录 hidden 状态并在 on_state 里 replace(plan...)
    hud_src = (root / "app" / "ui" / "overlay" / "hud.py").read_text(encoding="utf-8")
    assert "_hidden_aug_sig" in hud_src and "_hidden_shop" in hud_src and "_hidden_post" in hud_src
    assert "replace(" in hud_src and "_drop_from_active_dock" in hud_src
    assert "已关闭{label}浮层" in hud_src
    # 对局内备战席热键不应再触发换人/提示
    fake = types.SimpleNamespace(st=types.SimpleNamespace(phase="InProgress", bench=[1, 2]))
    GameSession.swap_bench(fake, 0)  # 非选人阶段直接返回，不抛错不弹 toast
    mw_src = (root / "app" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert 'getattr(self.session.st, "phase", "") == "ChampSelect"' in mw_src


def main() -> int:
    check_overlay_policy()
    check_shop_text_detection()
    check_shop_screen_regions()
    check_augment_does_not_flash()
    check_candidate_order_and_pick()
    check_honor_request()
    check_honor_retry_and_game_id()
    check_honor_without_vote_pool()
    check_augment_ignores_description_row()
    check_augment_wide_line_filter()
    check_augment_two_cards_publish()
    check_augment_rarity_suffix()
    check_bench_accepts_int_list()
    check_champ_offer_title_ratio()
    check_offer_slot_hysteresis()
    check_counter_items()
    check_premade_inference()
    check_short_augment_ocr()
    check_first_recommend_pick_rate()
    check_wegame_launch_flow()
    check_manual_honor_and_auto_return()
    check_no_video_easter_egg()
    check_brand_no_old_subtitle()
    check_automation_defaults_off()
    check_dev_mode_hidden()
    check_dataset_snapshot_current()
    check_rewards_missions_and_claims()
    check_home_recent_and_alignment_ui_source()
    check_auto_accept_toast_once()
    check_session_background_workers()
    check_client_redetect_and_discovery()
    check_four_augments_hotkeys()
    check_prepare_champ_select()
    check_dock_layout()
    check_gamepanel_and_playstyles()
    check_bench_tier_colors()
    check_augment_slots_ok()
    check_screen_downscale()
    check_lite_mode_threshold()
    check_ocr_tag_priority()
    check_shop_open_requires_confident_augments()
    check_shop_drag_expires()
    check_shop_block_does_not_stick()
    check_pending_pick_expires()
    check_shop_groups_and_synergy()
    check_champ_team_skips_local()
    check_champ_name_fallback()
    check_current_champion_without_completed_action()
    check_champ_identity_fallback()
    print("regressions OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
