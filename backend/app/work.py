from datetime import date
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import audit, get_current_user, get_db, require_roles
from app.models import Customer, Project, Task, User
from app.notify import send_slack

router = APIRouter(prefix="/api", tags=["work"])

ProjectStatus = Literal["planned", "active", "on_hold", "done"]
TaskStatus = Literal["todo", "doing", "done"]
Priority = Literal["low", "normal", "high"]


class InputModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    description: str | None = Field(default=None, max_length=2000)

    @field_validator("description")
    @classmethod
    def empty_to_none(cls, value):
        return value or None


class ProjectIn(InputModel):
    name: str = Field(min_length=1, max_length=200)
    customer_id: int | None = None
    status: ProjectStatus = "planned"
    start_date: date | None = None
    due_date: date | None = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError("마감일은 시작일보다 빠를 수 없습니다.")
        return self


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    customer_id: int | None
    customer_name: str | None
    status: str
    start_date: date | None
    due_date: date | None
    description: str | None


class TaskIn(InputModel):
    title: str = Field(min_length=1, max_length=200)
    project_id: int | None = None
    assignee_id: int | None = None
    status: TaskStatus = "todo"
    priority: Priority = "normal"
    due_date: date | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    project_id: int | None
    project_name: str | None
    assignee_id: int | None
    assignee_name: str | None
    status: str
    priority: str
    due_date: date | None
    description: str | None


class UserOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


def find(db: Session, model, item_id: int):
    item = db.get(model, item_id)
    if item is None or not item.is_active:
        raise HTTPException(status_code=404, detail="항목을 찾을 수 없습니다.")
    return item


def check_reference(db: Session, model, new_id, current_id=None):
    # 기존 연결은 유지하고, 새로 연결할 때만 대상이 유효한지 확인
    if new_id is None or new_id == current_id:
        return
    item = db.get(model, new_id)
    if item is None or not item.is_active:
        raise HTTPException(status_code=422, detail="연결할 대상이 없습니다.")


def save(db, item, schema, kind, action, request, user):
    db.flush()
    db.refresh(item)
    audit(
        db,
        f"{kind}_{action}",
        request,
        user_id=user.id,
        email=user.email,
        target_type=kind,
        target_id=item.id,
    )
    result = schema.model_validate(item)
    db.commit()
    return result


@router.get("/users", response_model=list[UserOption])
def list_users(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return db.scalars(select(User).where(User.is_active).order_by(User.name)).all()


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(
    status: ProjectStatus | None = None,
    customer_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Project).where(Project.is_active)
    if status:
        query = query.where(Project.status == status)
    if customer_id is not None:
        query = query.where(Project.customer_id == customer_id)
    query = query.order_by(Project.due_date.asc().nulls_last(), Project.id)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find(db, Project, project_id)


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(
    data: ProjectIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_reference(db, Customer, data.customer_id)
    project = Project(**data.model_dump(), created_by=user.id)
    db.add(project)
    return save(db, project, ProjectOut, "project", "create", request, user)


@router.put("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    data: ProjectIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = find(db, Project, project_id)
    check_reference(db, Customer, data.customer_id, project.customer_id)
    for key, value in data.model_dump().items():
        setattr(project, key, value)
    return save(db, project, ProjectOut, "project", "update", request, user)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(
    project_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    project = find(db, Project, project_id)
    remaining = db.scalar(
        select(Task.id)
        .where(Task.project_id == project_id, Task.is_active)
        .limit(1)
    )
    if remaining:
        raise HTTPException(status_code=409, detail="업무가 남아 있습니다.")
    project.is_active = False
    save(db, project, ProjectOut, "project", "delete", request, user)
    return Response(status_code=204)


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    status: TaskStatus | None = None,
    project_id: int | None = None,
    assignee_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Task).where(Task.is_active)
    if status:
        query = query.where(Task.status == status)
    if project_id is not None:
        query = query.where(Task.project_id == project_id)
    if assignee_id is not None:
        query = query.where(Task.assignee_id == assignee_id)
    query = query.order_by(Task.due_date.asc().nulls_last(), Task.id)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find(db, Task, task_id)


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(
    data: TaskIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_reference(db, Project, data.project_id)
    check_reference(db, User, data.assignee_id)
    task = Task(**data.model_dump(), created_by=user.id)
    db.add(task)
    return save(db, task, TaskOut, "task", "create", request, user)


@router.put("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    data: TaskIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = find(db, Task, task_id)
    check_reference(db, Project, data.project_id, task.project_id)
    check_reference(db, User, data.assignee_id, task.assignee_id)
    was_done = task.status == "done"
    for key, value in data.model_dump().items():
        setattr(task, key, value)
    result = save(db, task, TaskOut, "task", "update", request, user)
    if data.status == "done" and not was_done:
        background.add_task(send_slack, f"[DEMO] 업무 #{task_id} 완료")
    return result


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(
    task_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    task = find(db, Task, task_id)
    task.is_active = False
    save(db, task, TaskOut, "task", "delete", request, user)
    return Response(status_code=204)