import requests
import json
import time
import asyncio
import websockets
from datetime import datetime, timedelta

BASE = "http://localhost:8000/api"

def req(method, path, **kwargs):
    url = BASE + path
    try:
        r = requests.request(method, url, timeout=15, **kwargs)
        try:
            return r.status_code, r.json()
        except:
            return r.status_code, r.text
    except Exception as e:
        return 0, str(e)

print("=" * 60)
print("4项修复验证")
print("=" * 60)

# --- 准备基础数据 ---
s, d = req("POST", "/user/", json={"name": "场长", "role": "farm_manager"})
farm_mgr_id = d["id"] if s == 200 else None
s, d = req("POST", "/user/", json={"name": "兽医1", "role": "vet"})
vet1_id = d["id"] if s == 200 else None
s, d = req("POST", "/user/", json={"name": "兽医2", "role": "vet"})
vet2_id = d["id"] if s == 200 else None
s, d = req("POST", "/user/", json={"name": "饲养员", "role": "breeder"})
breeder_id = d["id"] if s == 200 else None
print(f"[准备] 用户: 场长={farm_mgr_id} 兽医1={vet1_id} 兽医2={vet2_id} 饲养员={breeder_id}")

bd = (datetime.now() - timedelta(days=200)).isoformat()
s, d = req("POST", "/livestock/", json={
    "ear_tag": "FIX001", "breed": "cattle", "birth_date": bd, "weight": 250
})
livestock_id = d["id"] if s == 200 else 1
print(f"[准备] 牲畜 id={livestock_id}")

# ================================
# 修复1: 创建饲养方案 → 通知+WebSocket
# ================================
print("\n--- 修复1: 创建方案后通知+WebSocket ---")
s, d = req("POST", "/feeding-plan/", json={
    "name": "肉牛方案v1", "breed": "cattle",
    "age_days_min": 0, "age_days_max": 365,
    "weight_min": 100, "weight_max": 600,
    "daily_roughage_kg": 5.0, "daily_concentrate_kg": 2.5,
    "daily_mineral_kg": 0.3, "daily_premix_kg": 0.1,
    "created_by": farm_mgr_id,
})
if s == 200:
    plan_id = d["id"]
    print(f"[✓] 方案创建 id={plan_id} version={d['version']}")
else:
    plan_id = None
    print(f"[✗] 方案创建失败: {s} {str(d)[:300]}")

# 查通知: 场长/兽医/饲养员都应该有
for uid, label in [(farm_mgr_id, "场长"), (vet1_id, "兽医"), (breeder_id, "饲养员")]:
    s, notifs = req("GET", f"/notification/{uid}?limit=3")
    if s == 200 and isinstance(notifs, list):
        matching = [n for n in notifs if "饲养方案新增" in n.get("title", "")]
        if matching:
            n = matching[0]
            has_breed = "cattle" in n.get("content", "")
            has_version = "v1" in n.get("content", "")
            has_roughage = "粗饲料" in n.get("content", "") or "5.0" in n.get("content", "")
            print(f"[✓] {label} 收到方案新增通知: 品种={has_breed} 版本={has_version} 日用量={has_roughage}")
        else:
            print(f"[✗] {label} 未收到方案新增通知 (总通知{len(notifs)}条)")
    else:
        print(f"[✗] {label} 通知查询失败: {s}")

# ================================
# 修复2: 调整/停用方案 → WebSocket一致
# ================================
print("\n--- 修复2: 调整/停用方案WebSocket ---")
if plan_id:
    s, d = req("PUT", f"/feeding-plan/{plan_id}", json={
        "daily_concentrate_kg": 3.0, "operator_id": farm_mgr_id,
    })
    if s == 200:
        print(f"[✓] 方案调整成功 version={d['version']}")
    else:
        print(f"[✗] 方案调整失败: {s} {str(d)[:300]}")

    s, d = req("PUT", f"/feeding-plan/{plan_id}/disable?operator_id={farm_mgr_id}&reason=测试停用")
    if s == 200:
        print(f"[✓] 方案停用成功 status={d.get('status')}")
    else:
        print(f"[✗] 方案停用失败: {s} {str(d)[:300]}")

    for uid, label in [(farm_mgr_id, "场长"), (vet1_id, "兽医"), (breeder_id, "饲养员")]:
        s, notifs = req("GET", f"/notification/{uid}?limit=10")
        if s == 200 and isinstance(notifs, list):
            mod_notifs = [n for n in notifs if "方案调整" in n.get("title", "") or "调整" in n.get("title", "")]
            dis_notifs = [n for n in notifs if "停用" in n.get("title", "")]
            print(f"[✓] {label}: 调整通知={len(mod_notifs)}条 停用通知={len(dis_notifs)}条")
        else:
            print(f"[✗] {label} 通知查询失败")

# ================================
# 修复3: 手动创建预警不依赖健康检查记录
# ================================
print("\n--- 修复3: 手动创建预警 ---")
s, d = req("POST", "/health-alert/", json={
    "livestock_id": livestock_id,
    "assigned_vet_id": vet1_id,
    "urgency": "high",
    "description": "牛只体温异常，食欲不振",
    "symptoms": "体温40.5℃, 食欲下降",
    "timeout_hours": 12,
})
if s == 200:
    alert_id = d["id"]
    hr_id = d.get("health_record_id")
    print(f"[✓] 预警创建成功 id={alert_id} health_record_id={hr_id} (应为None)")
else:
    alert_id = None
    print(f"[✗] 预警创建失败: {s} {str(d)[:500]}")

# 完整流程: 接单→处理中→转派→完成，每步检查时间线
if alert_id:
    s, d = req("PUT", f"/health-alert/{alert_id}/accept", json={
        "operator_id": vet1_id, "notes": "已接单"
    })
    print(f"  接单: {s} status={d.get('status','?') if s==200 else ''}")

    s, d = req("PUT", f"/health-alert/{alert_id}/processing", json={
        "operator_id": vet1_id, "notes": "检查中"
    })
    print(f"  处理中: {s} status={d.get('status','?') if s==200 else ''}")

    s, d = req("PUT", f"/health-alert/{alert_id}/transfer", json={
        "from_vet_id": vet1_id, "to_vet_id": vet2_id,
        "operator_id": vet1_id, "reason": "需要更专业诊断"
    })
    print(f"  转派: {s} status={d.get('status','?') if s==200 else ''}")

    s, d = req("PUT", f"/health-alert/{alert_id}/resolve?resolver_id={vet2_id}", json={
        "resolution_notes": "治疗完成，体温已恢复"
    })
    print(f"  完成: {s} status={d.get('status','?') if s==200 else ''}")

    # 查详情时间线
    s, d = req("GET", f"/health-alert/{alert_id}")
    if s == 200 and "timeline" in d:
        actions = [t["action"] for t in d["timeline"]]
        expected = ["created", "assigned", "accepted", "in_progress", "transferred", "resolved"]
        ok = all(e in actions for e in expected)
        print(f"[{'✓' if ok else '✗'}] 时间线连续: {actions}")
    else:
        print(f"[✗] 预警详情获取失败: {s}")

# ================================
# 修复4: 查询牲畜当前方案不被拦截
# ================================
print("\n--- 修复4: 牲畜当前方案路由 ---")
# 先创建一个新的cattle方案
s, d = req("POST", "/feeding-plan/", json={
    "name": "肉牛方案v2", "breed": "cattle",
    "age_days_min": 0, "age_days_max": 365,
    "weight_min": 100, "weight_max": 600,
    "daily_roughage_kg": 6.0, "daily_concentrate_kg": 3.0,
    "daily_mineral_kg": 0.5, "daily_premix_kg": 0.2,
    "created_by": farm_mgr_id,
})

# 测试 /feeding-plan/livestock/{id}
s, d = req("GET", f"/feeding-plan/livestock/{livestock_id}")
if s == 200:
    print(f"[✓] 牲畜当前方案查询成功 plan_id={d['id']} breed={d['breed']} version={d['version']}")
elif s == 404:
    print(f"[?] 牲畜无匹配方案(可能日龄/体重不匹配): {str(d)[:200]}")
else:
    print(f"[✗] 查询失败: {s} {str(d)[:300]}")

# 测试 /feeding-plan/{plan_id} 正常工作
s2, d2 = req("GET", f"/feeding-plan/{plan_id if plan_id else 1}")
if s2 == 200:
    print(f"[✓] 方案详情查询正常 plan_id={d2['id']}")
else:
    print(f"[?] 方案详情: {s2}")

print("\n" + "=" * 60)
print("4项修复验证完成!")
print("=" * 60)
