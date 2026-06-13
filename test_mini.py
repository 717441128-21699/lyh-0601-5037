import requests
import json

BASE = "http://localhost:8000/api"

def req(method, path, **kwargs):
    url = BASE + path
    try:
        r = requests.request(method, url, timeout=15, **kwargs)
        status = r.status_code
        try:
            data = r.json()
            return status, data
        except:
            return status, r.text
    except Exception as e:
        return 0, str(e)

print("=== 冒烟测试简化版 ===\n")

# 1. 健康检查
r = requests.get("http://localhost:8000/health-check", timeout=5)
print(f"[✓] 健康检查: {r.status_code} {r.json()}")

# 2. 创建用户
ok_users = 0
for role, name in [("farm_manager", "场长A"), ("vet", "兽医A"), ("vet", "兽医B"),
                   ("breeder", "饲养A"), ("procurement", "采购A")]:
    s, d = req("POST", "/user/", json={"name": name, "role": role})
    if s == 200:
        ok_users += 1
        print(f"[✓] 创建用户: {name}({role}) id={d['id']}")
    else:
        print(f"[✗] 创建用户失败 {name}: {s} {str(d)[:100]}")

# 3. 获取用户列表
s, users = req("GET", "/user/")
if s == 200:
    farm_mgr = next((u for u in users if u['role'] == 'farm_manager'), None)
    vet1 = next((u for u in users if u['role'] == 'vet'), None)
    vets = [u for u in users if u['role'] == 'vet']
    vet2 = vets[1] if len(vets) > 1 else vet1
    breeder = next((u for u in users if u['role'] == 'breeder'), None)
    procurement = next((u for u in users if u['role'] == 'procurement'), None)
    print(f"[✓] 用户列表: {len(users)}人")
else:
    print(f"[✗] 用户列表失败: {s}")
    users = []
    farm_mgr = vet1 = vet2 = breeder = procurement = None

# 4. 创建牲畜 (简化)
breeds_ok = 0
for i, (ear_tag, breed) in enumerate([("SMOKE001", "cattle"), ("SMOKE002", "sheep"), ("SMOKE003", "pig")]):
    from datetime import datetime, timedelta
    bd = (datetime.now() - timedelta(days=200)).isoformat()
    s, d = req("POST", "/livestock/", json={
        "ear_tag": ear_tag, "breed": breed,
        "birth_date": bd, "weight": 200 + i*50
    })
    if s == 200:
        breeds_ok += 1
        livestock_id = d['id']
        print(f"[✓] 牲畜 {ear_tag}({breed}) id={d['id']}")
    else:
        print(f"[✗] 牲畜失败 {ear_tag}: {s} {str(d)[:200]}")

# 5. 创建饲料库存
feed_ok = 0
for i, (ft, name, stk, safe) in enumerate([
    ("concentrate", "精饲料", 50.0, 200.0),
    ("roughage", "粗饲料", 10.0, 500.0),
]):
    s, d = req("POST", "/feed/", json={
        "feed_type": ft, "name": name, "stock_kg": stk, "safety_stock_kg": safe
    })
    if s == 200:
        feed_ok += 1
        feed_id = d['id']
        print(f"[✓] 饲料 {name} id={d['id']} 库存={d['stock_kg']}kg")
    else:
        print(f"[✗] 饲料失败 {name}: {s} {str(d)[:200]}")

# 6. 创建饲养方案
if farm_mgr:
    s, d = req("POST", "/feeding-plan/", json={
        "name": "肉牛标准方案v1", "breed": "cattle",
        "target_weight_gain_per_day": 1.2, "feed_conversion_ratio": 6.5,
        "concentrate_per_kg": 2.5, "roughage_per_kg": 5.0, "water_per_liter": 30.0,
        "created_by": farm_mgr['id']
    })
    if s == 200:
        plan_id = d['id']
        print(f"[✓] 饲养方案 id={d['id']} 版本={d['version']} 状态={d['status']}")
    else:
        plan_id = None
        print(f"[✗] 饲养方案失败: {s} {str(d)[:300]}")

    # 7. 调整饲养方案
    if plan_id:
        s, d = req("PUT", f"/feeding-plan/{plan_id}", json={
            "name": "肉牛标准方案v2(调整)",
            "concentrate_per_kg": 3.0, "target_weight_gain_per_day": 1.5,
        })
        if s == 200:
            print(f"[✓] 方案调整成功 版本={d['version']} name={d['name']}")
        else:
            print(f"[✗] 方案调整失败: {s} {str(d)[:300]}")

# 8. 创建疫苗库存
vac_ok = 0
for vname, vbreed, vstk, vsafe in [("口蹄疫", "cattle", 20, 100), ("猪瘟", "pig", 5, 50)]:
    s, d = req("POST", "/vaccine/inventory", json={
        "name": vname, "applicable_breed": vbreed,
        "stock_doses": vstk, "safety_stock_doses": vsafe
    })
    if s == 200:
        vac_ok += 1
        vac_id = d['id']
        print(f"[✓] 疫苗 {vname} id={d['id']} 库存={d['stock_doses']}剂")
    else:
        print(f"[✗] 疫苗失败 {vname}: {s} {str(d)[:200]}")

# 9. 健康预警流程
if vet1 and 'livestock_id' in dir():
    s, d = req("POST", "/health-alert/", json={
        "livestock_id": livestock_id, "assigned_vet_id": vet1['id'],
        "urgency": "high", "description": "体温异常", "symptoms": "体温偏高"
    })
    if s == 200:
        alert_id = d['id']
        print(f"[✓] 创建预警 id={d['id']} 状态={d['status']}")
    else:
        alert_id = None
        print(f"[✗] 创建预警失败: {s} {str(d)[:300]}")

    # 10. 预警详情 - 时间线
    if alert_id:
        s, d = req("GET", f"/health-alert/{alert_id}")
        if s == 200 and 'timeline' in d:
            print(f"[✓] 预警详情 时间线条数={len(d['timeline'])}")
        else:
            print(f"[?] 预警详情: {s}")

        # 11. 接单
        s, d = req("PUT", f"/health-alert/{alert_id}/accept", json={
            "operator_id": vet1['id'], "notes": "已接单"
        })
        if s == 200:
            print(f"[✓] 接单成功 状态={d.get('status','?')}")
        else:
            print(f"[✗] 接单失败: {s} {str(d)[:200]}")

        # 12. 处理中
        s, d = req("PUT", f"/health-alert/{alert_id}/processing", json={
            "operator_id": vet1['id'], "notes": "处理中"
        })
        if s == 200:
            print(f"[✓] 处理中 状态={d.get('status','?')}")
        else:
            print(f"[✗] 处理中失败: {s} {str(d)[:200]}")

        # 13. 转派
        if vet2 and vet2['id'] != vet1['id']:
            s, d = req("PUT", f"/health-alert/{alert_id}/transfer", json={
                "from_vet_id": vet1['id'], "to_vet_id": vet2['id'], "reason": "转派测试"
            })
            if s == 200:
                print(f"[✓] 转派成功 状态={d.get('status','?')}")
            else:
                print(f"[✗] 转派失败: {s} {str(d)[:200]}")

        # 14. 完成
        resolver = vet2['id'] if vet2 else vet1['id']
        s, d = req("PUT", f"/health-alert/{alert_id}/resolve?resolver_id={resolver}")
        if s == 200:
            print(f"[✓] 处理完成 状态={d.get('status','?')}")
        else:
            print(f"[✗] 处理完成失败: {s} {str(d)[:200]}")

        # 15. 完整时间线
        s, d = req("GET", f"/health-alert/{alert_id}")
        if s == 200 and 'timeline' in d:
            actions = [t['action'] for t in d['timeline']]
            print(f"[✓] 完整时间线: {actions}")
        else:
            print(f"[?] 完整时间线查询: {s}")

# 16. 饲料补货 + 流水
if procurement and 'feed_id' in dir():
    s, d = req("POST", f"/feed/{feed_id}/restock?quantity_kg=500&operator_id={procurement['id']}&remark=测试补货")
    if s == 200:
        print(f"[✓] 饲料补货 新库存={d['stock_kg']}kg")
    else:
        print(f"[✗] 饲料补货失败: {s} {str(d)[:200]}")

    s, d = req("GET", "/feed/logs?limit=10")
    if s == 200:
        print(f"[✓] 饲料流水条数={len(d)}")
        if d:
            print(f"    最新: {d[0]['operation_type']} {d[0]['quantity_kg']}kg by operator={d[0].get('operator_id')}")
    else:
        print(f"[✗] 饲料流水失败: {s}")

# 17. 疫苗补货 + 流水
if procurement and 'vac_id' in dir():
    s, d = req("POST", f"/vaccine/inventory/{vac_id}/restock?quantity_doses=200&operator_id={procurement['id']}&remark=测试疫苗补货")
    if s == 200:
        print(f"[✓] 疫苗补货 新库存={d['stock_doses']}剂")
    else:
        print(f"[✗] 疫苗补货失败: {s} {str(d)[:200]}")

    s, d = req("GET", "/vaccine/inventory/logs?limit=10")
    if s == 200:
        print(f"[✓] 疫苗流水条数={len(d)}")
        if d:
            print(f"    最新: {d[0]['operation_type']} {d[0]['quantity_doses']}剂")
    else:
        print(f"[✗] 疫苗流水失败: {s}")

# 18. 低库存检查 + 待办
s, d = req("POST", "http://localhost:8000/scheduler/trigger-low-stock-check")
print(f"\n触发低库存检查: {s} {str(d)[:100]}")

import time; time.sleep(3)
s, todos = req("GET", "/todo/?limit=10")
if s == 200:
    print(f"[✓] 待办列表: {len(todos)}条")
    for t in todos[:3]:
        print(f"    - {t['category']}: {t['title']} 状态={t['status']}")
else:
    print(f"[✗] 待办列表失败: {s} {str(todos)[:200]}")

# 19. 出栏汇总
from datetime import datetime, timedelta
sd = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
ed = (datetime.now() + timedelta(days=90)).strftime("%Y-%m-%d")
s, d = req("GET", f"/slaughter-prediction/summary?start_date={sd}&end_date={ed}")
if s == 200:
    summary = d.get('summary', [])
    print(f"[✓] 出栏汇总: {len(summary)}个品种")
else:
    print(f"[✗] 出栏汇总失败: {s} {str(d)[:200]}")

# 20. 调度器状态
s, d = req("GET", "http://localhost:8000/scheduler/status")
if s == 200 and d.get('running'):
    jobs = d.get('jobs', [])
    job_names = [j.get('name','?') for j in jobs]
    print(f"[✓] 调度器运行中, 任务={len(jobs)}个: {job_names}")
else:
    print(f"[?] 调度器状态: {s}")

# 21. 通知验证
for u, name in [(farm_mgr, "场长"), (vet1, "兽医A"), (breeder, "饲养员")]:
    if u:
        s, d = req("GET", f"/notification/{u['id']}?limit=5")
        cnt = len(d) if s == 200 and isinstance(d, list) else 0
        if cnt > 0:
            types = list(set([n.get('type','?') for n in d]))
            print(f"[✓] {name}通知: {cnt}条 类型={types}")

# 22. 关闭一个待办
if s == 200 and isinstance(todos, list) and todos and procurement:
    t = todos[0]
    s, d = req("PUT", f"/todo/{t['id']}/close", json={
        "closed_by_id": procurement['id'],
        "close_remark": "测试关闭"
    })
    if s == 200:
        print(f"[✓] 关闭待办 id={t['id']} 新状态={d.get('status','?')}")
    else:
        print(f"[✗] 关闭待办失败: {s} {str(d)[:200]}")

print("\n=== 冒烟测试结束 ===")
