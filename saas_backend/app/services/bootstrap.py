from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.entities import Faculty, Room, ScheduleEntry, Section, Subject, User
from app.services.seeder_bsanhs import seed_bsanhs_data


class BootstrapError(RuntimeError):
    pass


def bootstrap_demo(db: Session, username: str, password: str, tenant_id: str) -> dict:
    if not username or not password or not tenant_id:
        raise BootstrapError("Username, password, and tenant_id are required.")
    if db.query(User).filter(User.username == username).first():
        raise BootstrapError(f"Administrator '{username}' already exists.")

    tenant_models = (Faculty, Room, Subject, Section, ScheduleEntry)
    if any(
        db.query(model).filter(model.tenant_id == tenant_id).first()
        for model in tenant_models
    ):
        raise BootstrapError(
            f"Tenant '{tenant_id}' already contains data; refusing destructive reseed."
        )

    db.add(User(
        username=username,
        hashed_password=hash_password(password),
        role="admin",
        tenant_id=tenant_id,
    ))
    db.commit()

    result = seed_bsanhs_data(
        db,
        tenant_id=tenant_id,
        clear_existing=True,
        grade_level="Grade 10",
    )
    return {"username": username, "tenant_id": tenant_id, **result}
