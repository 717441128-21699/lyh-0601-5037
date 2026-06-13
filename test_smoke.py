import requests
import json
from datetime import datetime, timedelta

BASE = "http://localhost:8000/api"

def req(method, path, **kwargs):
    url = BASE + path
    print(f"\n=== {method} {path} ===")
    try:
        r = requests.request(method, url, timeout=15, **kwargs)
        print(f"Status: {r.status_code}")
        if r.status_code >= 400:
            print(f"Response: {r.text[:1000]}")
        else:
            try:
                data = r.json()
                out = json.dumps(data, ensure_ascii=False, indent=2)
                if len(out) > 1000:
                    out = out[:1000] + "...(truncated)"
                print(f"Response: {out}")
                return data
            except Exception:
                print(f"Response: {r.text[:500]}")
                return r.text
    except Exception as e:
        print(f"Error: {e}")
    return None

print("=" * 60)
print("智慧畜牧系统冒烟测试")
print("=" * 60)

# 1. 创建用户(枚举值都是小写)
users = {}
for role, name in [("farm_manager", "张场长"), ("vet", "李兽医"), ("vet", "王兽医"),
                   ("breeder", "赵饲养员"), ("procurement", "钱采购"), ("breeder", "孙饲养员")]:
    data = req("POST", "/user/", json={"name": name, "role": role})
    if data:
        users[f"{role}_{name}"] = data["id"]

print("\n用户IDs:", users)

# 2. 添加牲畜(品种枚举小写: cattle/sheep/pig/chicken)
breeds = ["cattle", "sheep", "pig"]
ear_tags = []
for i in range(6):
    breed = breeds[i % 3]
    ear_tag = f"TEST{i+1:04d}"
    ear_tags.append(ear_tag)
    bd = (datetime.now() - timedelta(days=180 + i * 30)).isoformat()
    req("POST", "/livestock/", json={
        "ear_tag": ear_tag, "breed": breed, "birth_date": bd,
        "weight": 150 + i * 20, "pen_number": f"P{i//2+1}"
    })

# 3. 添加饲料库存(feed_type: roughage/concentrate/mineral/premix)
feed_ids = []
for ft in [("concentrate", "精饲料", 50.0, 200.0), ("roughage", "粗饲料", 10.0, 500.0), ("mineral", "矿物质饲料", 200.0, 50.0)]:
    data = req("POST", "/feed/", json={
        "feed_type": ft[0], "name": ft[1], "stock_kg": ft[2], "safety_stock_kg": ft[3]
    })
    if data:
        feed_ids.append(data["id"])

print("\n饲料IDs:", feed_ids)

# 4. 创建饲养方案
plan_ids = []
for breed in breeds:
    data = req("POST", "/feeding-plan/", json={
        "name": f"{breed}标准方案v1",
        "breed": breed,
        "target_weight_gain_per_day": 1.2,
        "feed_conversion_ratio": 6.5,
        "concentrate_per_kg": 2.5,
        "roughage_per_kg": 5.0,
        "water_per_liter": 30.0,
        "created_by": users.get("farm_manager_张场长")
    })
    if data:
        plan_ids.append(data["id"])

print("\n方案IDs:", plan_ids)

# 5. 调整饲养方案(变更通知) - 异步执行
if plan_ids:
    req("PUT", f"/feeding-plan/{plan_ids[0]}", json={
        "name": f"{breeds[0]}标准方案v2(调整)",
        "concentrate_per_kg": 3.0,
        "target_weight_gain_per_day": 1.5,
    })

# 6. 生成喂食指令 - 异步执行
req("POST", "/feeding-instruction/generate", json={"livestock_id": 1})

# 7. 查询通知列表(验证方案变更通知)
for uid in [users.get("farm_manager_张场长"), users.get("vet_李兽医"), users.get("breeder_赵饲养员")]:
    if uid:
        req("GET", f"/notification/{uid}?limit=5")

# 8. 创建健康预警
req("POST", "/health-alert/", json={
    "livestock_id": 1,
    "health_record_id": None,
    "assigned_vet_id": users.get("vet_李兽医"),
    "urgency": "high",
    "description": "牛只体温异常，食欲不振",
    "symptoms": "体温40.5℃, 食欲下降, 精神萎靡"
})

# 9. 预警详情(时间线)
req("GET", "/health-alert/1")

# 10. 兽医接单
req("PUT", "/health-alert/1/accept", json={
    "operator_id": users.get("vet_李兽医"),
    "notes": "已收到，马上过去检查"
})

# 11. 处理中
req("PUT", "/health-alert/1/processing", json={
    "operator_id": users.get("vet_李兽医"),
    "notes": "正在进行基础检查"
})

# 12. 转派给另一个兽医
req("PUT", "/health-alert/1/transfer", json={
    "from_vet_id": users.get("vet_李兽医"),
    "to_vet_id": users.get("vet_王兽医"),
    "reason": "需要更专业的诊断"
})

# 13. 处理完成
req("PUT", f"/health-alert/1/resolve?resolver_id={users.get('vet_王兽医')}")

# 14. 预警详情(完整时间线)
req("GET", "/health-alert/1")

# 15. 饲料补货入库(写流水)
if feed_ids:
    fid = feed_ids[0]
    qty = 500
    op = users.get("procurement_钱采购")
    req("POST", f"/feed/{fid}/restock?quantity_kg={qty}&operator_id={op}&remark=月度常规补货")

# 16. 查询饲料流水
req("GET", "/feed/logs?limit=10")

# 17. 添加疫苗库存
vac_ids = []
for v in [("口蹄疫疫苗", "cattle", 20, 100), ("猪瘟疫苗", "pig", 5, 50), ("羊痘疫苗", "sheep", 30, 80)]:
    data = req("POST", "/vaccine/inventory", json={
        "name": v[0], "applicable_breed": v[1], "stock_doses": v[2], "safety_stock_doses": v[3]
    })
    if data:
        vac_ids.append(data["id"])

# 18. 疫苗补货
if vac_ids:
    vid = vac_ids[0]
    qty = 200
    op = users.get("procurement_钱采购")
    req("POST", f"/vaccine/inventory/{vid}/restock?quantity_doses={qty}&operator_id={op}&remark=紧急补货")

# 19. 查询疫苗流水
req("GET", "/vaccine/inventory/logs?limit=10")

# 20. 手动触发低库存检查
req("POST", "http://localhost:8000/scheduler/trigger-low-stock-check")

# 21. 等待一下，然后查询待办
import time; time.sleep(3)
req("GET", "/todo/?limit=10")

# 22. 创建市场订单
start_d = (datetime.now() + timedelta(days=30)).isoformat()
end_d = (datetime.now() + timedelta(days=60)).isoformat()
for b in breeds:
    req("POST", "/market-order/", json={
        "order_number": f"ORD-{b}-001",
        "breed": b, "quantity": 5, "total_weight_kg": 1500,
        "delivery_start_date": start_d, "delivery_end_date": end_d, "customer": f"{b}客户"
    })

# 23. 手动触发出栏预测
req("POST", "http://localhost:8000/scheduler/trigger-slaughter")

import time; time.sleep(5)

# 24. 出栏汇总
sd = (datetime.now() - timedelta(days=1)).isoformat()[:10]
ed = (datetime.now() + timedelta(days=90)).isoformat()[:10]
req("GET", f"/slaughter-prediction/summary?start_date={sd}&end_date={ed}")

# 25. 查询补栏计划
restock_plans = req("GET", "/restock-plan/?limit=5") or []
plan_id = None
if isinstance(restock_plans, list) and restock_plans:
    plan_id = restock_plans[0].get("id")

# 26. 审批补栏计划 - 异步执行
if plan_id:
    req("PUT", f"/restock-plan/{plan_id}/approve", json={
        "approved_by": users.get("farm_manager_张场长")
    })

# 27. 查询采购待办
if users.get("procurement_钱采购"):
    req("GET", f"/todo/?assignee_id={users.get('procurement_钱采购')}&limit=10")

# 28. 关闭一个低库存待办
todos = req("GET", "/todo/?category=feed_restock&limit=1") or []
if isinstance(todos, list) and todos:
    tid = todos[0]["id"]
    req("PUT", f"/todo/{tid}/close", json={
        "closed_by_id": users.get("procurement_钱采购"),
        "close_remark": "已完成补货，库存已恢复到安全线以上"
    })

# 29. 调度器状态
req("GET", "http://localhost:8000/scheduler/status")

print("\n" + "=" * 60)
print("冒烟测试完成!")
print("=" * 60)
