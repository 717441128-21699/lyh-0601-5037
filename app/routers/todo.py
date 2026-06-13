from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas import (
    TodoCreate, TodoOut, TodoUpdate, TodoClose,
)
from app.services.todo_service import (
    create_todo as svc_create_todo,
    get_todo as svc_get_todo,
    list_todos as svc_list_todos,
    update_todo as svc_update_todo,
    close_todo as svc_close_todo,
    delete_todo as svc_delete_todo,
)
from app.utils.enums import TodoStatus, TodoCategory

router_todo = APIRouter(prefix="/todo", tags=["待办任务"])


@router_todo.post("/", response_model=TodoOut, summary="创建待办任务")
def create_todo_endpoint(data: TodoCreate, db: Session = Depends(get_db)):
    return svc_create_todo(db, data)


@router_todo.get("/", response_model=List[TodoOut], summary="查询待办列表")
def list_todos_endpoint(
    status: Optional[TodoStatus] = Query(None),
    category: Optional[TodoCategory] = Query(None),
    assignee_id: Optional[int] = Query(None),
    created_by_id: Optional[int] = Query(None),
    limit: int = 100,
    db: Session = Depends(get_db),
):
    return svc_list_todos(
        db, status=status, category=category,
        assignee_id=assignee_id, created_by_id=created_by_id, limit=limit,
    )


@router_todo.get("/{todo_id}", response_model=TodoOut, summary="查询待办详情")
def get_todo_endpoint(todo_id: int, db: Session = Depends(get_db)):
    todo = svc_get_todo(db, todo_id)
    if not todo:
        raise HTTPException(status_code=404, detail="待办不存在")
    return todo


@router_todo.put("/{todo_id}", response_model=TodoOut, summary="更新待办")
def update_todo_endpoint(todo_id: int, data: TodoUpdate, db: Session = Depends(get_db)):
    todo = svc_update_todo(db, todo_id, data)
    if not todo:
        raise HTTPException(status_code=404, detail="待办不存在")
    return todo


@router_todo.put("/{todo_id}/close", response_model=TodoOut, summary="关闭待办")
def close_todo_endpoint(todo_id: int, data: TodoClose, db: Session = Depends(get_db)):
    todo = svc_close_todo(db, todo_id, data)
    if not todo:
        raise HTTPException(status_code=404, detail="待办不存在")
    return todo


@router_todo.delete("/{todo_id}", summary="删除待办")
def delete_todo_endpoint(todo_id: int, db: Session = Depends(get_db)):
    ok = svc_delete_todo(db, todo_id)
    if not ok:
        raise HTTPException(status_code=404, detail="待办不存在")
    return {"success": True, "message": "删除成功"}
