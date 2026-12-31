from __future__ import annotations

import copy
import json
from typing import Any

from app.core.clock import resolve_server_utc_now
from app.repositories.liveops_repo import LiveOpsRepository
from app.resources.registry import ResourceRegistry


def rich_text_from_plain(text: str, image_url: str = "") -> str:
    """Convert plain multi-line text into TapSDK billboard JSON rich content."""
    blocks: list[dict[str, Any]] = []
    if image_url.strip():
        blocks.append({"type": "image", "info": {"img_url": image_url.strip(), "description": ""}})
    lines = text.splitlines() if text.strip() else [""]
    for line in lines:
        blocks.append({"type": "paragraph", "children": [{"text": line}]})
    return json.dumps(blocks, ensure_ascii=False)


def plain_text_from_rich(content_str: str) -> tuple[str, str]:
    """Extract readable text and first image URL from TapSDK billboard rich JSON."""
    if not content_str:
        return "", ""
    try:
        blocks = json.loads(content_str)
    except (ValueError, TypeError):
        return str(content_str), ""
    if not isinstance(blocks, list):
        return str(content_str), ""
    img_url = ""
    lines: list[str] = []
    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        btype = blk.get("type")
        if btype == "image" and not img_url:
            img_url = str((blk.get("info") or {}).get("img_url") or "")
        elif "children" in blk and isinstance(blk["children"], list):
            line = "".join(str(c.get("text") or "") for c in blk["children"] if isinstance(c, dict))
            lines.append(line)
    return "\n".join(lines).strip(), img_url


class BillboardService:
    """Manages TapSDK billboard notice lists, detail views, skin patterns, and red-dot state."""

    def __init__(self, liveops_repo: LiveOpsRepository, resources: ResourceRegistry) -> None:
        self.liveops_repo = liveops_repo
        self.resources = resources

    def _current_now_ts(self) -> int:
        return int(resolve_server_utc_now(self.liveops_repo.get_virtual_clock()).timestamp())

    def _load_notices_state(self) -> dict[str, Any]:
        stored = self.liveops_repo.get_billboard_notices()
        if isinstance(stored, dict):
            return copy.deepcopy(stored)
        dot_defaults = self.resources.billboard_presets.dot_read_defaults.get("data") or {}
        return {
            "show_red_dot": int(dot_defaults.get("show_red_dot", 0)),
            "close_button_img": str(dot_defaults.get("close_button_img") or ""),
            "announcement_activity": {"success": True, "data": {"list": []}},
            "announcement_game": {"success": True, "data": {"list": []}},
            "details": {},
        }

    def get_pattern_detail_payload(self) -> dict[str, Any]:
        custom = self.liveops_repo.get_config_override("billboard_pattern")
        if isinstance(custom, dict):
            res = copy.deepcopy(custom)
        else:
            res = copy.deepcopy(self.resources.billboard_presets.pattern_detail_all)
        res["now"] = self._current_now_ts()
        return res

    def get_dot_read_payload(self) -> dict[str, Any]:
        bb = self._load_notices_state()
        base = copy.deepcopy(self.resources.billboard_presets.dot_read_defaults)
        data = base.setdefault("data", {})
        data["show_red_dot"] = 1 if int(bb.get("show_red_dot", 0)) == 1 else 0
        if bb.get("close_button_img"):
            data["close_button_img"] = str(bb["close_button_img"])
        base["success"] = True
        base["now"] = self._current_now_ts()
        return base

    def get_announcement_list_payload(self, section_key: str) -> dict[str, Any]:
        bb = self._load_notices_state()
        sec = bb.get(section_key)
        res = copy.deepcopy(sec) if isinstance(sec, dict) else {"success": True, "data": {"list": []}}
        res["success"] = True
        res["now"] = self._current_now_ts()
        return res

    def get_billboard_view(self) -> dict[str, Any]:
        bb = self._load_notices_state()
        act_data = ((bb.get("announcement_activity") or {}).get("data")) or {}
        game_data = ((bb.get("announcement_game") or {}).get("data")) or {}
        details_map = bb.get("details") if isinstance(bb.get("details"), dict) else {}

        def normalize_list(sec_data: dict[str, Any]) -> list[dict[str, Any]]:
            lst = list(sec_data.get("list") or [])
            lastest = sec_data.get("lastest") or {}
            lastest_id = lastest.get("id")
            out: list[dict[str, Any]] = []
            for item in lst:
                if not isinstance(item, dict):
                    continue
                nid = int(item.get("id") or 0)
                is_lastest = lastest_id is not None and int(lastest_id) == nid
                detail_entry = details_map.get(str(nid)) if isinstance(details_map, dict) else None
                if not isinstance(detail_entry, dict):
                    detail_entry = {}
                raw_content = str(
                    detail_entry.get("content")
                    or (lastest.get("content") if is_lastest else "")
                    or item.get("_content_raw")
                    or ""
                )
                long_title = str(
                    detail_entry.get("long_title")
                    or (lastest.get("long_title") if is_lastest else "")
                    or item.get("_long_title")
                    or item.get("short_title")
                    or ""
                )
                plain, img = plain_text_from_rich(raw_content)
                out.append(
                    {
                        "id": nid,
                        "type": str(item.get("type") or "activity"),
                        "short_title": str(item.get("short_title") or ""),
                        "long_title": long_title,
                        "content_text": plain,
                        "image_url": img,
                        "raw_content": raw_content,
                        "jump_location": str(item.get("jump_location") or "content"),
                        "jump_link": str(item.get("jump_link") or ""),
                        "publish_time": int(item.get("publish_time") or 0),
                        "expire_time": int(item.get("expire_time") or 0),
                    }
                )
            return out

        return {
            "show_red_dot": bool(int(bb.get("show_red_dot", 0)) == 1),
            "activity_notices": normalize_list(act_data),
            "game_notices": normalize_list(game_data),
        }

    def get_billboard_detail(self, notice_id: int) -> dict[str, Any]:
        bb = self._load_notices_state()
        now_ts = self._current_now_ts()

        details_map = bb.get("details") if isinstance(bb.get("details"), dict) else {}
        entry = details_map.get(str(notice_id))
        if isinstance(entry, dict):
            return {
                "success": True,
                "data": {
                    "id": notice_id,
                    "content": str(entry.get("content") or "[]"),
                    "short_title": str(entry.get("short_title") or ""),
                    "long_title": str(entry.get("long_title") or entry.get("short_title") or ""),
                },
                "now": now_ts,
            }

        for sec_key in ("announcement_game", "announcement_activity"):
            sec_data = ((bb.get(sec_key) or {}).get("data")) or {}
            lastest = sec_data.get("lastest") or {}
            if lastest.get("id") is not None and int(lastest["id"]) == notice_id:
                return {
                    "success": True,
                    "data": {
                        "id": notice_id,
                        "content": str(lastest.get("content") or "[]"),
                        "short_title": str(lastest.get("short_title") or ""),
                        "long_title": str(lastest.get("long_title") or lastest.get("short_title") or ""),
                    },
                    "now": now_ts,
                }
            for item in sec_data.get("list") or []:
                if isinstance(item, dict) and item.get("id") is not None and int(item["id"]) == notice_id:
                    short_title = str(item.get("short_title") or "")
                    long_title = str(item.get("_long_title") or short_title)
                    content = str(item.get("_content_raw") or rich_text_from_plain(long_title))
                    return {
                        "success": True,
                        "data": {
                            "id": notice_id,
                            "content": content,
                            "short_title": short_title,
                            "long_title": long_title,
                        },
                        "now": now_ts,
                    }

        return {
            "success": True,
            "data": {"id": notice_id, "content": "[]", "short_title": "", "long_title": ""},
            "now": now_ts,
        }

    def update_billboard(
        self,
        *,
        show_red_dot: bool,
        activity_notices: list[dict[str, Any]],
        game_notices: list[dict[str, Any]],
    ) -> None:
        bb = self._load_notices_state()
        now_ts = self._current_now_ts()
        prev_details = bb.get("details") if isinstance(bb.get("details"), dict) else {}
        next_details: dict[str, dict[str, Any]] = {}

        bb["show_red_dot"] = 1 if show_red_dot else 0
        if not bb.get("close_button_img"):
            dot_defaults = self.resources.billboard_presets.dot_read_defaults.get("data") or {}
            bb["close_button_img"] = str(dot_defaults.get("close_button_img") or "")

        def apply_section(key: str, notices: list[dict[str, Any]], default_type: str) -> None:
            sec = bb.setdefault(key, {"success": True, "data": {}})
            data = sec.setdefault("data", {})
            lst: list[dict[str, Any]] = []
            resolved_contents: list[tuple[int, str, str, str]] = []
            for idx, n in enumerate(notices):
                nid = int(n.get("id") or (now_ts + idx))
                short_title = str(n.get("short_title") or "").strip() or f"公告 {nid}"
                long_title = str(n.get("long_title") or "").strip() or short_title
                raw_content = str(n.get("raw_content") or "").strip()
                content_text = str(n.get("content_text") or "")
                image_url = str(n.get("image_url") or "").strip()
                if not raw_content and isinstance(prev_details.get(str(nid)), dict):
                    raw_content = str(prev_details[str(nid)].get("content") or "").strip()

                parsed_plain, parsed_img = (
                    plain_text_from_rich(raw_content) if raw_content.startswith("[") else ("", "")
                )
                if raw_content.startswith("[") and (
                    (not content_text and not image_url)
                    or (parsed_plain == content_text.strip() and parsed_img == image_url)
                ):
                    content_json = raw_content
                elif content_text or image_url:
                    content_json = rich_text_from_plain(content_text, image_url=image_url)
                else:
                    content_json = raw_content or rich_text_from_plain(long_title)
                lst.append(
                    {
                        "id": nid,
                        "type": str(n.get("type") or default_type),
                        "short_title": short_title,
                        "jump_location": str(n.get("jump_location") or "content"),
                        "jump_link": str(n.get("jump_link") or ""),
                        "publish_time": int(n.get("publish_time") or now_ts),
                        "expire_time": int(n.get("expire_time") or 0),
                    }
                )
                next_details[str(nid)] = {
                    "id": nid,
                    "content": content_json,
                    "short_title": short_title,
                    "long_title": long_title,
                }
                resolved_contents.append((nid, content_json, short_title, long_title))

            data["list"] = lst
            if resolved_contents:
                first_id, first_content, first_short, first_long = resolved_contents[0]
                data["lastest"] = {
                    "id": first_id,
                    "content": first_content,
                    "short_title": first_short,
                    "long_title": first_long,
                }
            else:
                data.pop("lastest", None)

        apply_section("announcement_activity", activity_notices, "activity")
        apply_section("announcement_game", game_notices, "update")
        bb["details"] = next_details
        self.liveops_repo.set_billboard_notices(bb)

    def to_legacy_billboard_dict(self) -> dict[str, Any]:
        """Synthesize full legacy billboard payload for /admin/api/v1/configs inspection."""
        bb = self._load_notices_state()
        return {
            "pattern_detail_all": self.get_pattern_detail_payload(),
            "dot_read": self.get_dot_read_payload(),
            "announcement_activity": self.get_announcement_list_payload("announcement_activity"),
            "announcement_game": self.get_announcement_list_payload("announcement_game"),
            "details": copy.deepcopy(bb.get("details") or {}),
        }

    def apply_legacy_billboard_dict(self, payload: dict[str, Any]) -> None:
        if isinstance(payload.get("pattern_detail_all"), dict):
            pat = copy.deepcopy(payload["pattern_detail_all"])
            pat.pop("now", None)
            self.liveops_repo.set_config_override("billboard_pattern", pat)
        dot_data = ((payload.get("dot_read") or {}).get("data")) or {}
        notices_payload = {
            "show_red_dot": 1 if int(dot_data.get("show_red_dot", 0)) == 1 else 0,
            "close_button_img": str(dot_data.get("close_button_img") or ""),
            "announcement_activity": payload.get("announcement_activity") or {"success": True, "data": {"list": []}},
            "announcement_game": payload.get("announcement_game") or {"success": True, "data": {"list": []}},
            "details": payload.get("details") if isinstance(payload.get("details"), dict) else {},
        }
        self.liveops_repo.set_billboard_notices(notices_payload)
