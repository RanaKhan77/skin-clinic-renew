"""Synthetic data generator (F-01-T10). Every value is invented; nothing comes from the current
application. Names come from Faker; mobile numbers use the 90000 prefix so they are recognisable as
test numbers.

Later features add their own generators here (patients F-06, bills F-11, stock F-14).
"""

from dataclasses import dataclass, field

from faker import Faker
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.security import hash_password
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserBranch, UserRole
from app.modules.org.models import Branch, Organisation


def sync_permissions(db: Session) -> int:
    """Insert or update the permission table from the code list; deactivate removed codes."""
    existing = {p.code: p for p in db.query(Permission).all()}
    for code, (module, description) in PERMISSIONS.items():
        row = existing.pop(code, None)
        if row is None:
            db.add(Permission(code=code, module=module, description=description))
        else:
            row.module, row.description, row.is_active = module, description, True
    for row in existing.values():
        row.is_active = False
    db.flush()
    return len(PERMISSIONS)


@dataclass
class SyntheticWorld:
    organisation: Organisation
    branches: list[Branch]
    users: dict[str, AppUser] = field(default_factory=dict)
    roles: dict[str, Role] = field(default_factory=dict)


class Synthetic:
    def __init__(self, db: Session, seed: int = 1234) -> None:
        self.db = db
        self.fake = Faker("en_IN")
        self.fake.seed_instance(seed)
        self._seed = seed % 100
        self._mobile = 0

    def mobile(self) -> str:
        """90000 + two seed digits + a three-digit counter: unique per generator seed."""
        self._mobile += 1
        return f"90000{self._seed:02d}{self._mobile:03d}"

    def organisation(self, code: str) -> Organisation:
        org = Organisation(code=code, name=f"{self.fake.last_name()} Skin Studio {code}")
        self.db.add(org)
        self.db.flush()
        return org

    def branch(self, org: Organisation, code: str) -> Branch:
        branch = Branch(
            organisation_id=org.id,
            code=code,
            name=f"{self.fake.city()} Clinic {code}",
            address=self.fake.address(),
            phone=self.mobile(),
        )
        self.db.add(branch)
        self.db.flush()
        return branch

    def role(self, org: Organisation, code: str, permissions: list[str]) -> Role:
        role = Role(organisation_id=org.id, code=code, name=code.replace("_", " ").title())
        self.db.add(role)
        self.db.flush()
        perm_ids = {p.code: p.id for p in self.db.query(Permission).filter(Permission.code.in_(permissions))}
        for code_ in permissions:
            self.db.add(
                RolePermission(organisation_id=org.id, role_id=role.id, permission_id=perm_ids[code_])
            )
        self.db.flush()
        return role

    def user(
        self,
        org: Organisation,
        username: str,
        password: str,
        *,
        roles: list[Role],
        branches: list[Branch],
        all_branches: bool = False,
    ) -> AppUser:
        user = AppUser(
            organisation_id=org.id,
            username=username,
            full_name=self.fake.name(),
            mobile=self.mobile(),
            password_hash=hash_password(password),
            all_branches=all_branches,
        )
        self.db.add(user)
        self.db.flush()
        for role in roles:
            self.db.add(UserRole(organisation_id=org.id, user_id=user.id, role_id=role.id))
        for i, branch in enumerate(branches):
            self.db.add(
                UserBranch(organisation_id=org.id, user_id=user.id, branch_id=branch.id, is_default=i == 0)
            )
        self.db.flush()
        return user

    def world(self, org_code: str, *, password: str, branch_count: int = 2) -> SyntheticWorld:
        """An organisation with branches, an admin (all branches) and a front-desk user per branch."""
        sync_permissions(self.db)
        org = self.organisation(org_code)
        branches = [self.branch(org, f"{org_code}{i + 1}") for i in range(branch_count)]
        admin_role = self.role(org, "admin", list(PERMISSIONS))
        desk_role = self.role(org, "front_desk", [])
        world = SyntheticWorld(org, branches, roles={"admin": admin_role, "front_desk": desk_role})
        world.users["admin"] = self.user(
            org,
            f"{org_code.lower()}.admin",
            password,
            roles=[admin_role],
            branches=branches,
            all_branches=True,
        )
        for b in branches:
            world.users[f"desk_{b.code}"] = self.user(
                org, f"{b.code.lower()}.desk", password, roles=[desk_role], branches=[b]
            )
        return world
