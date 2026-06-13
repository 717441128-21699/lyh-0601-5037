import requests
import json
import time
import threading
import websocket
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


class WSListener(threading.Thread):
    def __init__(self, role: str, user_id: int):
        super().__init__(daemon=True)
        self.role = role
        self.user_id = user_id
        self.messages: List[dict] = []
        self.connected = threading.Event()
        self._stop = False

    def run(self):
        uri = f"{WS_BASE}/{self.user_id}"
        try:
            ws = websocket.create_connection(uri, timeout=10)
            self.connected.set()
            print(f"    [WS] {self.role} (uid={self.user_id}) 已连接")
            ws.settimeout(1.0)
            while not self._stop:
                try:
                    raw = ws.recv()
                    try:
                        msg = json.loads(raw)
                    except Exception:
                        msg = {"raw": raw}
                    self.messages.append(msg)
                    print(f"    [WS] {self.role:<13}: {msg.get('type')} | action={msg.get('action','-')} | "
                          f"{json.dumps(msg, ensure_ascii=False)[:180]}")
                except websocket.WebSocketTimeoutException:
                    continue
                except Exception:
                    break
            ws.close()
        except Exception as e:
            print(f"    [WS] {self.role} 连接失败: {e}")

    def stop(self):
        self._stop = True


print("=" * 70)
print("WebSocket + 通知列表 一致性真实验收 (线程版)")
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
    "ear_tag": f"AC{int(time.time())%100000:05d}",
    "breed": "cattle", "birth_date": bd, "weight": 300,
})
livestock_id = d["id"] if s == 200 else 1
print(f"  ✓ 牲畜 id={livestock_id}")


# ========== 建立3个角色WebSocket长连接 ==========
print("\n--- 建立 WebSocket 长连接 (3个角色) ---")
listeners: Dict[str, WSListener] = {}
for role, info in users.items():
    l = WSListener(role, info["id"])
    l.start()
    listeners[role] = l

time.sleep(2)
for role, l in listeners.items():
    if not l.connected.is_set():
        print(f"  ✗ {role} WebSocket 未连上")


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

time.sleep(4)

checks_pass = 0
for role in ["farm_manager", "vet", "breeder"]:
    uid = users[role]["id"]
    s, notifs = req("GET", f"/notification/{uid}?limit=10")
    matching_notifs = [n for n in notifs if "饲养方案新增" in n.get("title", "")] if s == 200 and isinstance(notifs, list) else []
    matching_ws = [m for m in listeners[role].messages if m.get("type") == "feeding_plan_update" and m.get("action") == "created"]

    has_notif = len(matching_notifs) > 0
    has_ws = len(matching_ws) > 0
    ws_breed_ok = matching_ws[0].get("breed") == "cattle" if matching_ws else False
    ws_version_ok = matching_ws[0].get("version") == 1 if matching_ws else False
    notif_plan_match = matching_notifs[0].get("related_id") == plan_id if matching_notifs and plan_id else False
    ws_plan_match = matching_ws[0].get("plan_id") == plan_id if matching_ws and plan_id else False

    ok = has_notif and has_ws and ws_breed_ok and ws_version_ok and notif_plan_match and ws_plan_match
    if ok: checks_pass += 1
    print(f"  {'✓' if ok else '✗'} {role}: 通知={has_notif} WS={has_ws} WS品种={ws_breed_ok} WS版本={ws_version_ok} 通知related_id匹配={notif_plan_match} WS plan_id匹配={ws_plan_match}")

print(f"  创建方案验收: {checks_pass}/3 角色通过")


# ========== 操作2: 调整饲养方案 ==========
print("\n--- 操作2: 调整饲养方案 ---")
if plan_id:
    s, d = req("PUT", f"/feeding-plan/{plan_id}", json={
        "daily_concentrate_kg": 3.5,
        "operator_id": users["farm_manager"]["id"],
    })
    if s == 200:
        new_version = d.get("version")
        print(f"  ✓ 方案调整 version={new_version}")
    else:
        new_version = None
        print(f"  ✗ 方案调整失败 {s} {str(d)[:300]}")

time.sleep(4)

checks_pass = 0
for role in ["farm_manager", "vet", "breeder"]:
    uid = users[role]["id"]
    s, notifs = req("GET", f"/notification/{uid}?limit=20")
    matching_notifs = [n for n in notifs if "方案调整" in n.get("title", "") or "调整方案" in n.get("title", "")] if s == 200 and isinstance(notifs, list) else []
    matching_ws = [m for m in listeners[role].messages if m.get("type") == "feeding_plan_update" and m.get("action") == "modified"]

    has_notif = len(matching_notifs) > 0
    has_ws = len(matching_ws) > 0
    ws_has_changes = bool(matching_ws[-1].get("changes")) if matching_ws else False
    ws_has_breed = bool(matching_ws[-1].get("breed")) if matching_ws else False
    notif_plan_match = matching_notifs[0].get("related_id") == plan_id if matching_notifs and plan_id else False

    ok = has_notif and has_ws and ws_has_changes and ws_has_breed and notif_plan_match
    if ok: checks_pass += 1
    print(f"  {'✓' if ok else '✗'} {role}: 通知={has_notif} WS={has_ws} WS有变更={ws_has_changes} WS有品种={ws_has_breed} related_id匹配={notif_plan_match}")
    if matching_ws:
        print(f"      WS最新变更: {json.dumps(matching_ws[-1].get('changes'), ensure_ascii=False)}")

print(f"  调整方案验收: {checks_pass}/3 角色通过")


# ========== 操作3: 停用饲养方案 ==========
print("\n--- 操作3: 停用饲养方案 ---")
if plan_id:
    s, d = req("PUT", f"/feeding-plan/{plan_id}/disable?operator_id={users['farm_manager']['id']}&reason=WS验收停用")
    if s == 200:
        print(f"  ✓ 方案停用 status={d.get('status')}")
    else:
        print(f"  ✗ 方案停用失败 {s} {str(d)[:300]}")

time.sleep(4)

checks_pass = 0
for role in ["farm_manager", "vet", "breeder"]:
    uid = users[role]["id"]
    s, notifs = req("GET", f"/notification/{uid}?limit=30")
    matching_notifs = [n for n in notifs if "停用" in n.get("title", "")] if s == 200 and isinstance(notifs, list) else []
    matching_ws = [m for m in listeners[role].messages if m.get("type") == "feeding_plan_update" and m.get("action") == "disabled"]

    has_notif = len(matching_notifs) > 0
    has_ws = len(matching_ws) > 0
    ws_msg = matching_ws[-1] if matching_ws else {}
    ws_has_breed = bool(ws_msg.get("breed"))
    ws_has_old_status = bool(ws_msg.get("old_status")) and ws_msg.get("old_status") != "disabled"
    ws_has_reason = ws_msg.get("reason") == "WS验收停用"
    ws_has_usage = all([ws_msg.get(k) is not None for k in ["daily_roughage_kg", "daily_concentrate_kg"]])

    notif_content = matching_notifs[0].get("content", "") if matching_notifs else ""
    notif_has_version = "版本：v" in notif_content
    notif_has_usage = "日用量：" in notif_content
    notif_has_reason = "停用原因：WS验收停用" in notif_content
    notif_has_old_status = "停用前状态：" in notif_content

    ok = (has_notif and has_ws and ws_has_breed and ws_has_old_status and ws_has_reason and ws_has_usage
          and notif_has_version and notif_has_usage and notif_has_reason and notif_has_old_status)
    if ok: checks_pass += 1
    print(f"  {'✓' if ok else '✗'} {role}: 通知={has_notif} WS={has_ws}")
    print(f"      WS: breed={ws_msg.get('breed')} old_status={ws_msg.get('old_status')} reason={ws_msg.get('reason')} "
          f"roughage={ws_msg.get('daily_roughage_kg')} concentrate={ws_msg.get('daily_concentrate_kg')}")
    if matching_notifs:
        print(f"      通知: 版本={notif_has_version} 日用量={notif_has_usage} 原因={notif_has_reason} 原状态={notif_has_old_status}")
        print(f"      通知内容: {notif_content[:160]}")

print(f"  停用方案验收: {checks_pass}/3 角色通过")


# ========== 操作4: 方案详情变更历史 ==========
print("\n--- 操作4: 方案详情 - 变更历史验证 ---")
if plan_id:
    s, d = req("GET", f"/feeding-plan/{plan_id}")
    if s == 200 and "changes" in d:
        changes = d["changes"]
        print(f"  ✓ 变更历史 {len(changes)} 条")
        all_ok = True
        for c in changes:
            ct = c["change_type"]
            old = json.loads(c.get("old_values") or "{}")
            new = json.loads(c.get("new_values") or "{}")
            if ct == "disabled":
                old_status = old.get("status", "?")
                new_status = new.get("status", "?")
                ok = old_status != "disabled" and new_status == "disabled"
                if not ok: all_ok = False
                print(f"    {'✓' if ok else '✗'} 停用记录: old_status={old_status} new_status={new_status} (要求: old≠disabled, new=disabled)")
            print(f"    {ct}: {c['description']}")
        print(f"  {'✓' if all_ok else '✗'} 变更历史验收")


# ========== 收尾 ==========
for l in listeners.values():
    l.stop()

print("\n" + "=" * 70)
print("WebSocket + 通知列表 验收完成!")
print("=" * 70)
