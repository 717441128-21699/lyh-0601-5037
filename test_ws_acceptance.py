import requests
import json
import time
import asyncio
import websockets
from datetime import datetime, timedelta
from typing import Dict, List

BASE = "http://localhost:8000/api"
WS_BASE = "ws://localhost:8000/api/notification/ws"


def req(method, path, **kwargs):
    url = BASE + path
    r = requests.request(method, url, timeout=15, **kwargs)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text


class RoleCollector:
    def __init__(self):
        self.messages: Dict[str, List[dict]] = {"farm_manager": [], "vet": [], "breeder": []}

    def add(self, role: str, msg: dict):
        self.messages[role].append(msg)
        print(f"    [WS] {role:<13} 收到: {msg.get('type')} | {json.dumps(msg, ensure_ascii=False)[:200]}")


async def ws_reader(role: str, user_id: int, collector: RoleCollector, stop_event: asyncio.Event):
    uri = f"{WS_BASE}/{user_id}"
    try:
        async with websockets.connect(uri, ping_interval=5) as ws:
            print(f"    [WS] {role} (uid={user_id}) 已连接")
            while not stop_event.is_set():
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    try:
                        msg = json.loads(raw)
                    except Exception:
                        msg = {"raw": raw}
                    collector.add(role, msg)
                except asyncio.TimeoutError:
                    continue
                except Exception:
                    break
    except Exception as e:
        print(f"    [WS] {role} 连接失败: {e}")


print("=" * 70)
print("WebSocket + 通知列表 一致性真实验收")
print("=" * 70)

# ========== 准备数据 ==========
print("\n--- 准备：创建用户和牲畜 ---")
users = {}
for role, name in [("farm_manager", "验收场长"), ("vet", "验收兽医"), ("breeder", "验收饲养员")]:
    s, d = req("POST", "/user/", json={"name": name, "role": role})
    if s == 200:
        users[role] = {"id": d["id"], "name": name}
        print(f"  ✓ {role}: {name} id={d['id']}")

bd = (datetime.now() - timedelta(days=200)).isoformat()
s, d = req("POST", "/livestock/", json={
    "ear_tag": f"WS{int(time.time())%100000:05d}",
    "breed": "cattle", "birth_date": bd, "weight": 300,
})
livestock_id = d["id"] if s == 200 else 1
print(f"  ✓ 牲畜 id={livestock_id}")


# ========== 建立3个角色WebSocket长连接 ==========
print("\n--- 建立 WebSocket 长连接 (3个角色) ---")
collector = RoleCollector()
stop = asyncio.Event()

async def ws_phase():
    tasks = []
    for role, info in users.items():
        t = asyncio.create_task(ws_reader(role, info["id"], collector, stop))
        tasks.append(t)
    await asyncio.sleep(1.5)
    return tasks

tasks = asyncio.run(asyncio.wait_for(ws_phase(), timeout=5))


# ========== 操作1: 创建饲养方案 ==========
print("\n--- 操作1: 创建饲养方案 ---")
s, d = req("POST", "/feeding-plan/", json={
    "name": "WS验收肉牛方案v1",
    "breed": "cattle",
    "age_days_min": 0, "age_days_max": 365,
    "weight_min": 100, "weight_max": 700,
    "daily_roughage_kg": 5.5, "daily_concentrate_kg": 2.8,
    "daily_mineral_kg": 0.4, "daily_premix_kg": 0.15,
    "created_by": users["farm_manager"]["id"],
})
if s == 200:
    plan_id = d["id"]
    plan_version = d["version"]
    print(f"  ✓ 方案创建 plan_id={plan_id} version={plan_version}")
else:
    plan_id = None
    print(f"  ✗ 方案创建失败 {s} {str(d)[:300]}")

time.sleep(3)

# 验证通知列表和 WS 一致性
checks_pass = 0
for role in ["farm_manager", "vet", "breeder"]:
    uid = users[role]["id"]
    s, notifs = req("GET", f"/notification/{uid}?limit=5")
    matching_notifs = [n for n in notifs if "饲养方案新增" in n.get("title", "")] if s == 200 and isinstance(notifs, list) else []
    matching_ws = [m for m in collector.messages[role] if m.get("type") == "feeding_plan_update" and m.get("action") == "created"]

    has_notif = len(matching_notifs) > 0
    has_ws = len(matching_ws) > 0
    ws_breed_ok = matching_ws[0].get("breed") == "cattle" if matching_ws else False
    ws_version_ok = matching_ws[0].get("version") == 1 if matching_ws else False

    ok = has_notif and has_ws and ws_breed_ok and ws_version_ok
    if ok: checks_pass += 1
    print(f"  {'✓' if ok else '✗'} {role}: 通知列表={has_notif} WS={has_ws} WS品种={ws_breed_ok} WS版本={ws_version_ok}")
    if matching_ws:
        print(f"      WS详情: action={matching_ws[0].get('action')} version={matching_ws[0].get('version')} "
              f"breed={matching_ws[0].get('breed')} 粗饲料={matching_ws[0].get('daily_roughage_kg')}")

print(f"  创建方案验收: {checks_pass}/3 角色通过")


# ========== 操作2: 调整饲养方案 ==========
print("\n--- 操作2: 调整饲养方案 ---")
if plan_id:
    before = len(collector.messages["farm_manager"])
    s, d = req("PUT", f"/feeding-plan/{plan_id}", json={
        "daily_concentrate_kg": 3.5,
        "target_weight_gain_per_day": 1.8,
        "operator_id": users["farm_manager"]["id"],
    })
    if s == 200:
        print(f"  ✓ 方案调整 version={d.get('version')}")
    else:
        print(f"  ✗ 方案调整失败 {s} {str(d)[:300]}")

time.sleep(3)

checks_pass = 0
for role in ["farm_manager", "vet", "breeder"]:
    uid = users[role]["id"]
    s, notifs = req("GET", f"/notification/{uid}?limit=10")
    matching_notifs = [n for n in notifs if "方案调整" in n.get("title", "") or "调整方案" in n.get("title", "")] if s == 200 and isinstance(notifs, list) else []
    matching_ws = [m for m in collector.messages[role] if m.get("type") == "feeding_plan_update" and m.get("action") == "modified"]

    has_notif = len(matching_notifs) > 0
    has_ws = len(matching_ws) > 0
    ws_has_changes = bool(matching_ws[0].get("changes")) if matching_ws else False
    ws_has_breed = bool(matching_ws[0].get("breed")) if matching_ws else False

    ok = has_notif and has_ws and ws_has_changes and ws_has_breed
    if ok: checks_pass += 1
    print(f"  {'✓' if ok else '✗'} {role}: 通知列表={has_notif} WS={has_ws} WS有变更={ws_has_changes} WS有品种={ws_has_breed}")
    if matching_ws:
        print(f"      WS详情: changes={json.dumps(matching_ws[0].get('changes'), ensure_ascii=False)} "
              f"change_desc={matching_ws[0].get('change_desc')}")

print(f"  调整方案验收: {checks_pass}/3 角色通过")


# ========== 操作3: 停用饲养方案 ==========
print("\n--- 操作3: 停用饲养方案 ---")
if plan_id:
    s, d = req("PUT", f"/feeding-plan/{plan_id}/disable?operator_id={users['farm_manager']['id']}&reason=WS验收停用")
    if s == 200:
        print(f"  ✓ 方案停用 status={d.get('status')}")
    else:
        print(f"  ✗ 方案停用失败 {s} {str(d)[:300]}")

time.sleep(3)

checks_pass = 0
for role in ["farm_manager", "vet", "breeder"]:
    uid = users[role]["id"]
    s, notifs = req("GET", f"/notification/{uid}?limit=10")
    matching_notifs = [n for n in notifs if "停用" in n.get("title", "")] if s == 200 and isinstance(notifs, list) else []
    matching_ws = [m for m in collector.messages[role] if m.get("type") == "feeding_plan_update" and m.get("action") == "disabled"]

    has_notif = len(matching_notifs) > 0
    has_ws = len(matching_ws) > 0
    ws_has_breed = bool(matching_ws[0].get("breed")) if matching_ws else False
    ws_has_old_status = bool(matching_ws[0].get("old_status")) and matching_ws[0].get("old_status") != "disabled" if matching_ws else False
    ws_has_reason = matching_ws[0].get("reason") == "WS验收停用" if matching_ws else False
    ws_has_usage = all([matching_ws[0].get(k) is not None for k in ["daily_roughage_kg", "daily_concentrate_kg"]]) if matching_ws else False

    notif_has_version = "版本：" in (matching_notifs[0].get("content", "") if matching_notifs else "")
    notif_has_usage = "日用量：" in (matching_notifs[0].get("content", "") if matching_notifs else "")

    ok = has_notif and has_ws and ws_has_breed and ws_has_old_status and ws_has_reason and ws_has_usage and notif_has_version and notif_has_usage
    if ok: checks_pass += 1
    print(f"  {'✓' if ok else '✗'} {role}: 通知={has_notif} WS={has_ws} WS品种={ws_has_breed} WS原状态={ws_has_old_status} WS原因={ws_has_reason} WS日用量={ws_has_usage}")
    if matching_ws:
        w = matching_ws[0]
        print(f"      WS详情: breed={w.get('breed')} old_status={w.get('old_status')} reason={w.get('reason')} "
              f"roughage={w.get('daily_roughage_kg')} concentrate={w.get('daily_concentrate_kg')}")
    if matching_notifs:
        content = matching_notifs[0].get("content", "")
        print(f"      通知内容摘要: {content[:150]}")

print(f"  停用方案验收: {checks_pass}/3 角色通过")


# ========== 操作4: 方案详情变更历史 ==========
print("\n--- 操作4: 方案详情 - 变更历史验证 ---")
if plan_id:
    s, d = req("GET", f"/feeding-plan/{plan_id}")
    if s == 200 and "changes" in d:
        changes = d["changes"]
        print(f"  ✓ 变更历史 {len(changes)} 条")
        for c in changes:
            ct = c["change_type"]
            old = json.loads(c.get("old_values") or "{}")
            new = json.loads(c.get("new_values") or "{}")
            if ct == "disabled":
                old_status = old.get("status", "?")
                new_status = new.get("status", "?")
                ok = old_status != "disabled" and new_status == "disabled"
                print(f"    {'✓' if ok else '✗'} 停用记录 old_status={old_status} new_status={new_status} (要求: old≠disabled, new=disabled)")
            print(f"    {ct}: {c['description']}")


# ========== 收尾 ==========
stop.set()
print("\n" + "=" * 70)
print("WebSocket + 通知列表 验收完成!")
print("=" * 70)
